"""DuckDB connection and strict per-dataset schema isolation layer."""

import re
from pathlib import Path
from typing import Iterable, Set
import duckdb

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config


DOMAIN_SCHEMAS: Set[str] = {
    "olist",
    "rees46",
    "hillstrom",
    "criteo",
    "uci_retail",
    "thelook",
}
GOVERNANCE_SCHEMA = "meta"

SQL_LINE_COMMENT_RE = re.compile(r"--[^\n]*")
SQL_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
SQL_SINGLE_QUOTED_RE = re.compile(r"'(?:''|[^'])*'")
SCHEMA_REF_RE = re.compile(
    r'(?:^|[^\w.])"?([a-zA-Z_][a-zA-Z0-9_]*)"?\s*\.\s*"?[a-zA-Z_][a-zA-Z0-9_]*"?'
)
PARQUET_PATH_RE = re.compile(r"parquet[/\\]([^/\\'\"]+)[/\\]", re.IGNORECASE)
FORBIDDEN_SESSION_SQL_RE = re.compile(r"\b(USE|ATTACH|DETACH)\b", re.IGNORECASE)


class CrossSchemaViolationError(ValueError):
    """Raised when SQL attempts to join or access multiple domain schemas together."""


def get_connection(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
    read_only: bool = False,
) -> duckdb.DuckDBPyConnection:
    """Open a UTC-normalized DuckDB connection to the configured warehouse file."""
    active_cfg = cfg or load_config()
    db_path = active_cfg.duckdb_file(root)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=read_only)
    con.execute("SET TimeZone = 'UTC';")
    return con


def init_isolated_schemas(
    con: duckdb.DuckDBPyConnection,
    cfg: MarginLensConfig | None = None,
) -> None:
    """Create isolated schemas for each registered domain plus governance metadata."""
    active_cfg = cfg or load_config()
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {GOVERNANCE_SCHEMA};")
    for domain in active_cfg.domains.values():
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {domain.schema_name};")

    con.execute(
        """
        CREATE TABLE IF NOT EXISTS meta.ingestion_runs (
            run_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            dataset_id VARCHAR,
            table_name VARCHAR,
            source_file VARCHAR,
            row_count BIGINT,
            raw_bytes BIGINT,
            parquet_bytes BIGINT
        );
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS meta.qa_audit_log (
            audit_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            dataset_id VARCHAR,
            check_name VARCHAR,
            severity VARCHAR,
            metric_value DOUBLE,
            detail VARCHAR
        );
        """
    )


def assert_no_cross_schema_sql(
    sql_text: str,
    allowed_schema: str,
    known_schemas: Iterable[str] = DOMAIN_SCHEMAS,
) -> None:
    """Verify a domain SQL query never references tables or Parquet files from another domain."""
    known = {s.lower() for s in known_schemas}
    allowed = allowed_schema.lower()
    if allowed not in known:
        raise CrossSchemaViolationError(
            f"Allowed schema '{allowed_schema}' is not a registered domain schema."
        )

    # Remove SQL comments first so commented examples cannot trigger false positives
    no_comments = SQL_BLOCK_COMMENT_RE.sub(" ", SQL_LINE_COMMENT_RE.sub(" ", sql_text))

    # Inspect quoted file paths (e.g. read_parquet('data/parquet/olist/...') or wildcard globs)
    for match in PARQUET_PATH_RE.finditer(no_comments):
        folder = match.group(1).lower()
        if "*" in folder or "?" in folder or (folder in known and folder != allowed):
            raise CrossSchemaViolationError(
                f"Cross-domain Parquet path blocked: query for '{allowed}' referenced '{folder}'."
            )

    # Strip string literals before scanning <schema>.<table> identifiers or USE/ATTACH statements
    code_only = SQL_SINGLE_QUOTED_RE.sub(" '' ", no_comments)
    if FORBIDDEN_SESSION_SQL_RE.search(code_only):
        raise CrossSchemaViolationError(
            "Session-switching or external database statements (USE/ATTACH/DETACH) are blocked in domain SQL."
        )

    referenced_schemas = {
        match.group(1).lower()
        for match in SCHEMA_REF_RE.finditer(code_only)
        if match.group(1).lower() in known
    }
    foreign_schemas = referenced_schemas - {allowed}
    if foreign_schemas:
        raise CrossSchemaViolationError(
            f"Cross-schema SQL access blocked: query for '{allowed}' referenced {sorted(foreign_schemas)}."
        )


def register_parquet_views(
    con: duckdb.DuckDBPyConnection,
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> int:
    """Bind each domain's Parquet files strictly as views inside its own DuckDB schema."""
    active_cfg = cfg or load_config()
    init_isolated_schemas(con, active_cfg)
    registered = 0

    for domain in active_cfg.domains.values():
        p_dir = domain.parquet_path(root)
        if not p_dir.exists():
            continue
        for pq_file in sorted(p_dir.glob("*.parquet")):
            table_name = pq_file.stem
            abs_pq = pq_file.resolve().as_posix()
            con.execute(
                f"CREATE OR REPLACE VIEW {domain.schema_name}.{table_name} "
                f"AS SELECT * FROM read_parquet('{abs_pq}');"
            )
            registered += 1
    return registered
