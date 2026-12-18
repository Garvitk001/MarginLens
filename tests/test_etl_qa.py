"""Tests for Phase 1 domain isolation, ingestion integrity, schema parity, and Data QA."""

import pytest

from marginlens.config import PROJECT_ROOT, load_config
from marginlens.db import (
    CrossSchemaViolationError,
    assert_no_cross_schema_sql,
    get_connection,
)


def test_config_loads_all_six_domains():
    cfg = load_config()
    expected = {"olist", "rees46", "hillstrom", "criteo", "uci_retail", "thelook"}
    assert set(cfg.domains.keys()) == expected
    with pytest.raises(ValueError, match="Unknown dataset_id"):
        cfg.get_domain("nonexistent_source")


def test_cross_schema_sql_guard_blocks_foreign_joins_and_parquet_paths():
    good_sql = "SELECT COUNT(*) FROM olist.orders o JOIN olist.order_items oi ON o.order_id = oi.order_id;"
    assert_no_cross_schema_sql(good_sql, allowed_schema="olist")

    # Comment mentioning another schema should not false-positive
    commented_sql = "-- Note: unlike thelook.orders, olist uses BRL\nSELECT COUNT(*) FROM olist.orders;"
    assert_no_cross_schema_sql(commented_sql, allowed_schema="olist")

    # Direct schema join or quoted schema join must fail
    bad_sql = 'SELECT * FROM "olist"."orders" o JOIN "thelook"."orders" t ON o.order_id = t.order_id;'
    with pytest.raises(CrossSchemaViolationError):
        assert_no_cross_schema_sql(bad_sql, allowed_schema="olist")

    # Direct read_parquet bypass pointing at another dataset's folder or wildcard must fail
    bad_parquet_sql = "SELECT * FROM read_parquet('data/parquet/olist/orders.parquet');"
    with pytest.raises(CrossSchemaViolationError):
        assert_no_cross_schema_sql(bad_parquet_sql, allowed_schema="thelook")

    bad_glob_sql = "SELECT * FROM read_parquet('data/parquet/*/*.parquet');"
    with pytest.raises(CrossSchemaViolationError):
        assert_no_cross_schema_sql(bad_glob_sql, allowed_schema="olist")

    # Session switching via USE / ATTACH must fail
    with pytest.raises(CrossSchemaViolationError):
        assert_no_cross_schema_sql("USE olist; SELECT * FROM orders;", allowed_schema="thelook")


def test_sql_files_do_not_cross_schema_boundaries():
    sql_dir = PROJECT_ROOT / "sql"
    for sql_file in sql_dir.rglob("*.sql"):
        text = sql_file.read_text(encoding="utf-8")
        for schema in ("olist", "rees46", "hillstrom", "criteo", "uci_retail", "thelook"):
            if f"{schema}." in text.lower() or f"parquet/{schema}/" in text.lower():
                assert_no_cross_schema_sql(text, allowed_schema=schema)
                break


def test_parquet_files_and_duckdb_views_populated():
    cfg = load_config()
    con = get_connection(cfg, read_only=True)
    try:
        runs = con.execute(
            "SELECT dataset_id, table_name, row_count FROM meta.ingestion_runs;"
        ).fetchall()
        assert len(runs) == 18
        for ds_id, table_name, row_count in runs:
            assert row_count > 0, f"{ds_id}.{table_name} ingested 0 rows"
            schema = cfg.get_domain(ds_id).schema_name
            cnt = con.execute(f"SELECT COUNT(*) FROM {schema}.{table_name};").fetchone()[0]
            assert cnt == row_count

        fails = con.execute(
            "SELECT dataset_id, check_name, detail FROM meta.qa_audit_log WHERE severity = 'FAIL';"
        ).fetchall()
        assert fails == [], f"Data QA failures detected: {fails}"
    finally:
        con.close()


def test_phase1_schema_fixes_verified():
    con = get_connection(read_only=True)
    try:
        # 1. Olist zip prefixes must be 5 digits zero-padded across customers, sellers, geolocation
        for tbl, col in [
            ("customers", "customer_zip_code_prefix"),
            ("sellers", "seller_zip_code_prefix"),
            ("geolocation", "geolocation_zip_code_prefix"),
        ]:
            min_len, max_len = con.execute(
                f"SELECT MIN(LENGTH({col})), MAX(LENGTH({col})) FROM olist.{tbl};"
            ).fetchone()
            assert (min_len, max_len) == (5, 5), f"olist.{tbl}.{col} zip padding broken: {(min_len, max_len)}"

        # 2. TheLook orders & order_items timestamps must all be uniform TIMESTAMPTZ (not mixed naive TIMESTAMP)
        for tbl in ("orders", "order_items"):
            types = {
                row[0]: row[1]
                for row in con.execute(f"DESCRIBE thelook.{tbl};").fetchall()
            }
            for ts_col in ("created_at", "shipped_at", "delivered_at", "returned_at"):
                assert "WITH TIME ZONE" in types[ts_col], f"thelook.{tbl}.{ts_col} is {types[ts_col]}"

        # 3. Gender columns must be VARCHAR (not BOOLEAN)
        for tbl in ("orders", "users"):
            g_type = dict(
                (r[0], r[1]) for r in con.execute(f"DESCRIBE thelook.{tbl};").fetchall()
            )["gender"]
            assert g_type == "VARCHAR"
    finally:
        con.close()


def test_data_quality_report_exists():
    report = PROJECT_ROOT / "docs" / "data_quality_report.md"
    assert report.exists()
    text = report.read_text(encoding="utf-8")
    assert "Ingestion & ZSTD Parquet Compression Summary" in text
    assert "Domain-Isolated Data Quality Findings" in text
