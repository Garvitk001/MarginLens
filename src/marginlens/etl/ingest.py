"""Out-of-core ingestion from raw CSV/CSV.GZ/XLSX into ZSTD Parquet per isolated domain."""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List
import duckdb
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq

from marginlens.config import DomainConfig, MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import get_connection, init_isolated_schemas, register_parquet_views


@dataclass(frozen=True)
class IngestResult:
    dataset_id: str
    table_name: str
    source_file: str
    row_count: int
    raw_bytes: int
    parquet_bytes: int


EXPLICIT_CSV_TYPES: Dict[str, str] = {
    "gender": "VARCHAR",
    "postal_code": "VARCHAR",
    "customer_zip_code_prefix": "VARCHAR",
    "seller_zip_code_prefix": "VARCHAR",
    "geolocation_zip_code_prefix": "VARCHAR",
    "user_session": "VARCHAR",
    "category_code": "VARCHAR",
    "brand": "VARCHAR",
    "sku": "VARCHAR",
    "created_at": "TIMESTAMPTZ",
    "shipped_at": "TIMESTAMPTZ",
    "delivered_at": "TIMESTAMPTZ",
    "returned_at": "TIMESTAMPTZ",
    "event_time": "TIMESTAMPTZ",
}

# Normalize Olist 4-digit Sao Paulo zip prefixes (e.g. '9790' -> '09790') to match 5-digit geolocation
TABLE_SELECT_PROJECTIONS: Dict[tuple[str, str], str] = {
    ("olist", "customers"): (
        "customer_id, customer_unique_id, "
        "LPAD(TRIM(customer_zip_code_prefix), 5, '0') AS customer_zip_code_prefix, "
        "customer_city, customer_state"
    ),
    ("olist", "sellers"): (
        "seller_id, "
        "LPAD(TRIM(seller_zip_code_prefix), 5, '0') AS seller_zip_code_prefix, "
        "seller_city, seller_state"
    ),
    ("olist", "geolocation"): (
        "LPAD(TRIM(geolocation_zip_code_prefix), 5, '0') AS geolocation_zip_code_prefix, "
        "geolocation_lat, geolocation_lng, geolocation_city, geolocation_state"
    ),
}


def _stream_csv_to_parquet(
    con: duckdb.DuckDBPyConnection,
    src_path: Path,
    dest_parquet: Path,
    extra_select: str = "*",
) -> int:
    """Use DuckDB out-of-core COPY to convert CSV or CSV.GZ into ZSTD Parquet."""
    dest_parquet.parent.mkdir(parents=True, exist_ok=True)
    src_posix = src_path.resolve().as_posix()
    dest_posix = dest_parquet.resolve().as_posix()

    header_cols = {
        row[0]
        for row in con.execute(
            f"DESCRIBE SELECT * FROM read_csv_auto('{src_posix}', header=true, all_varchar=true);"
        ).fetchall()
    }
    type_overrides = {
        col: dtype for col, dtype in EXPLICIT_CSV_TYPES.items() if col in header_cols
    }
    types_clause = (
        ", types={" + ", ".join(f"'{k}': '{v}'" for k, v in type_overrides.items()) + "}"
        if type_overrides
        else ""
    )
    # Full scan for files <= 100 MB so rare late-file types are never misinferred
    sample_size = -1 if src_path.stat().st_size <= 100 * 1024 * 1024 else 500_000

    con.execute(
        f"""
        COPY (
            SELECT {extra_select}
            FROM read_csv_auto(
                '{src_posix}',
                header=true,
                sample_size={sample_size},
                ignore_errors=false{types_clause}
            )
        )
        TO '{dest_posix}' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )
    row = con.execute(f"SELECT COUNT(*) FROM read_parquet('{dest_posix}');").fetchone()
    return int(row[0]) if row else 0


def _stream_uci_xlsx_to_parquet(src_path: Path, dest_parquet: Path) -> int:
    """Stream both sheets of online_retail_II.xlsx into a single ZSTD Parquet file."""
    dest_parquet.parent.mkdir(parents=True, exist_ok=True)
    schema = pa.schema(
        [
            ("invoice_no", pa.string()),
            ("stock_code", pa.string()),
            ("description", pa.string()),
            ("quantity", pa.int64()),
            ("invoice_date", pa.timestamp("us")),
            ("unit_price", pa.float64()),
            ("customer_id", pa.string()),
            ("country", pa.string()),
            ("source_sheet", pa.string()),
        ]
    )

    wb = openpyxl.load_workbook(src_path, read_only=True, data_only=True)
    total_rows = 0
    batch: List[Dict[str, object]] = []
    batch_size = 50_000

    with pq.ParquetWriter(dest_parquet, schema, compression="zstd") as writer:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_iter = ws.iter_rows(values_only=True)
            next(rows_iter, None)  # skip header row
            for raw_row in rows_iter:
                if raw_row is None or all(v is None for v in raw_row):
                    continue
                inv, stock, desc, qty, dt, price, cust, country = (list(raw_row) + [None] * 8)[:8]
                cust_str = None
                if cust is not None:
                    cust_str = str(int(cust)) if isinstance(cust, (int, float)) else str(cust).strip()
                batch.append(
                    {
                        "invoice_no": str(inv).strip() if inv is not None else None,
                        "stock_code": str(stock).strip() if stock is not None else None,
                        "description": str(desc).strip() if desc is not None else None,
                        "quantity": int(qty) if qty is not None else None,
                        "invoice_date": dt,
                        "unit_price": float(price) if price is not None else None,
                        "customer_id": cust_str,
                        "country": str(country).strip() if country is not None else None,
                        "source_sheet": sheet_name,
                    }
                )
                if len(batch) >= batch_size:
                    writer.write_table(pa.Table.from_pylist(batch, schema=schema))
                    total_rows += len(batch)
                    batch.clear()
        if batch:
            writer.write_table(pa.Table.from_pylist(batch, schema=schema))
            total_rows += len(batch)
            batch.clear()

    wb.close()
    return total_rows


def _record_run(con: duckdb.DuckDBPyConnection, res: IngestResult) -> None:
    con.execute(
        """
        INSERT INTO meta.ingestion_runs
            (dataset_id, table_name, source_file, row_count, raw_bytes, parquet_bytes)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        [
            res.dataset_id,
            res.table_name,
            res.source_file,
            res.row_count,
            res.raw_bytes,
            res.parquet_bytes,
        ],
    )


def _ingest_csv_directory(
    con: duckdb.DuckDBPyConnection,
    domain: DomainConfig,
    root: Path,
    rename_map: Dict[str, str] | None = None,
) -> List[IngestResult]:
    """Ingest all CSV/CSV.GZ files inside a domain's raw directory."""
    raw_dir = domain.raw_path(root)
    pq_dir = domain.parquet_path(root)
    results: List[IngestResult] = []
    mapping = rename_map or {}

    files = sorted(list(raw_dir.glob("*.csv")) + list(raw_dir.glob("*.csv.gz")))
    for src in files:
        stem = src.name
        base_name = stem[:-7] if stem.endswith(".csv.gz") else src.stem
        table_name = mapping.get(src.name, base_name)
        dest = pq_dir / f"{table_name}.parquet"
        projection = TABLE_SELECT_PROJECTIONS.get((domain.dataset_id, table_name), "*")

        row_count = _stream_csv_to_parquet(con, src, dest, extra_select=projection)
        res = IngestResult(
            dataset_id=domain.dataset_id,
            table_name=table_name,
            source_file=src.relative_to(root).as_posix(),
            row_count=row_count,
            raw_bytes=src.stat().st_size,
            parquet_bytes=dest.stat().st_size,
        )
        _record_run(con, res)
        results.append(res)
    return results


def _ingest_uci(
    con: duckdb.DuckDBPyConnection,
    domain: DomainConfig,
    root: Path,
) -> List[IngestResult]:
    src = domain.raw_path(root) / "online_retail_II.xlsx"
    dest = domain.parquet_path(root) / "transactions.parquet"
    row_count = _stream_uci_xlsx_to_parquet(src, dest)
    res = IngestResult(
        dataset_id=domain.dataset_id,
        table_name="transactions",
        source_file=src.relative_to(root).as_posix(),
        row_count=row_count,
        raw_bytes=src.stat().st_size,
        parquet_bytes=dest.stat().st_size,
    )
    _record_run(con, res)
    return [res]


DOMAIN_RENAME_MAPS: Dict[str, Dict[str, str]] = {
    "olist": {
        "olist_customers_dataset.csv": "customers",
        "olist_geolocation_dataset.csv": "geolocation",
        "olist_order_items_dataset.csv": "order_items",
        "olist_order_payments_dataset.csv": "order_payments",
        "olist_order_reviews_dataset.csv": "order_reviews",
        "olist_orders_dataset.csv": "orders",
        "olist_products_dataset.csv": "products",
        "olist_sellers_dataset.csv": "sellers",
        "product_category_name_translation.csv": "category_translation",
    },
    "rees46": {"rees46_2019_nov_3m.csv": "events"},
    "hillstrom": {"hillstrom_email.csv": "experiments"},
    "criteo": {"criteo-research-uplift-v2.1.csv.gz": "experiments"},
    "thelook": {},
}


def run_ingestion(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
    dataset_ids: List[str] | None = None,
) -> List[IngestResult]:
    """Ingest all (or selected) configured domains into ZSTD Parquet and register views."""
    active_cfg = cfg or load_config()
    targets = dataset_ids or list(active_cfg.domains.keys())
    all_results: List[IngestResult] = []

    con = get_connection(active_cfg, root=root)
    try:
        init_isolated_schemas(con, active_cfg)
        handlers: Dict[str, Callable[[duckdb.DuckDBPyConnection, DomainConfig, Path], List[IngestResult]]] = {
            "uci_retail": _ingest_uci,
        }

        for ds_id in targets:
            domain = active_cfg.get_domain(ds_id)
            con.execute("DELETE FROM meta.ingestion_runs WHERE dataset_id = ?;", [ds_id])
            if ds_id in handlers:
                all_results.extend(handlers[ds_id](con, domain, root))
            else:
                all_results.extend(
                    _ingest_csv_directory(con, domain, root, DOMAIN_RENAME_MAPS.get(ds_id))
                )

        register_parquet_views(con, active_cfg, root=root)
    finally:
        con.close()

    return all_results


if __name__ == "__main__":
    results = run_ingestion()
    for r in results:
        ratio = (r.raw_bytes / r.parquet_bytes) if r.parquet_bytes else 0.0
        print(
            f"[{r.dataset_id}] {r.table_name}: {r.row_count:,} rows | "
            f"{r.raw_bytes/1048576:.2f} MB -> {r.parquet_bytes/1048576:.2f} MB ({ratio:.1f}x)"
        )
