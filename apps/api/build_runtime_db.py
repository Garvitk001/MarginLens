"""Build a lightweight (~4 MB) runtime DuckDB warehouse for Render/Docker API hosting.

Materializes only the pre-aggregated marts and Hillstrom RCT table needed by
FastAPI endpoints (`apps/api/services.py` and `mix_shift.py`) from the compact
Parquet files committed under `data/marts/` and `data/parquet/hillstrom/`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable, Tuple

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import get_connection, init_isolated_schemas


RUNTIME_TABLES: Tuple[Tuple[str, str, str], ...] = (
    ("thelook", "mart_unit_economics", "data/marts/thelook_unit_economics.parquet"),
    ("thelook", "mart_return_pareto", "data/marts/thelook_return_pareto.parquet"),
    ("thelook", "mart_cohorts_90d", "data/marts/thelook_cohorts_90d.parquet"),
    ("thelook", "mart_split_dc_slices", "data/marts/thelook_split_dc_slices.parquet"),
    ("olist", "mart_orders_sla", "data/marts/olist_orders_sla.parquet"),
    ("olist", "mart_unit_logistics", "data/marts/olist_unit_logistics.parquet"),
    ("uci_retail", "mart_customer_yr1_yr2", "data/marts/uci_customer_yr1_yr2.parquet"),
    ("rees46", "funnel_summary", "data/marts/rees46_funnel_summary.parquet"),
    ("hillstrom", "experiments", "data/parquet/hillstrom/experiments.parquet"),
)


def build_runtime_duckdb(
    root: Path = PROJECT_ROOT,
    cfg: MarginLensConfig | None = None,
    force: bool = False,
    tables: Iterable[Tuple[str, str, str]] = RUNTIME_TABLES,
) -> Path:
    """Create the compact runtime DuckDB file from committed marts if missing or forced."""
    active_cfg = cfg or load_config()
    db_path = active_cfg.duckdb_file(root)
    if db_path.exists() and not force:
        return db_path

    if db_path.exists() and force:
        db_path.unlink()

    con = get_connection(active_cfg, root=root, read_only=False)
    try:
        init_isolated_schemas(con, active_cfg)
        for schema_name, table_name, rel_parquet in tables:
            parquet_path = (root / rel_parquet).resolve()
            if not parquet_path.exists():
                raise FileNotFoundError(f"Required runtime mart parquet missing: {parquet_path}")
            posix_path = parquet_path.as_posix()
            con.execute(
                f"CREATE OR REPLACE TABLE {schema_name}.{table_name} AS "
                f"SELECT * FROM read_parquet('{posix_path}');"
            )
    finally:
        con.close()
    return db_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build lightweight runtime DuckDB for API serving.")
    parser.add_argument("--force", action="store_true", help="Rebuild even if DuckDB already exists.")
    args = parser.parse_args()
    db_path = build_runtime_duckdb(force=args.force)
    size_mb = db_path.stat().st_size / (1024 * 1024)
    print(f"Runtime DuckDB ready at {db_path} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
