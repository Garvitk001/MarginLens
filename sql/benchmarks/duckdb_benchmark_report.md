# MarginLens — Phase 2 SQL Query Optimization Benchmark (DuckDB)

| Benchmark Query | Domain Schema | Raw Scan Median (ms) | Pre-Aggregated Mart Median (ms) | Speedup |
| :--- | :--- | ---: | ---: | ---: |
| Olist Deduplicated Geo + Logistics | `olist` | 88.79 | 3.19 | **27.8x** |
| REES46 3M-Event Funnel Scan vs Mart | `rees46` | 111.32 | 1.50 | **74.0x** |
| TheLook DC x Category Margin Pareto | `thelook` | 17.29 | 1.24 | **14.0x** |

## Sample `EXPLAIN ANALYZE` Plans (Mart Layer)

### Olist Deduplicated Geo + Logistics
```text
╭─ Summary ───────────╮
│ Total Time: 0.0039s │
│ Data Read: 234.5 kB │
╰─────────────────────╯
╭─ Hash Group By ───────────────────────────────────────────────╮
│ Groups: #0                                                    │
│ Aggregates: sum(#1), sum(#2), sum(#3)                         │
│ 27 rows                                                   0µs │
╰───────────────────────────────┒┎──────────────────────────────╯
╭─ Projection ──────────────────┚┖──────────────────────────────╮
│ Projections: customer_state, item_count, gmv_brl,             │
│              total_freight_brl                                │
│ 30,205 rows                                               0µs │
╰───────────────────────────────┒┎──────────────────────────────╯
╭─ Table Scan ──────────────────┚┖──────────
```

### REES46 3M-Event Funnel Scan vs Mart
```text
╭─ Summary ───────────╮
│ Total Time: 0.0015s │
│ Data Read:  19.7 kB │
╰─────────────────────╯
╭─ Ungrouped Aggregate ──────────────────────────────────────────╮
│ Aggregates: sum(#0), sum(#1), sum(#2)                          │
│ 1 row                                                      0µs │
╰────────────────────────────────┒┎──────────────────────────────╯
╭─ Projection ───────────────────┚┖──────────────────────────────╮
│ Projections: view_sessions, cart_after_view_sessions,          │
│              total_purchasing_sessions                         │
│ 647 rows                                                   0µs │
╰────────────────────────────────┒┎──────────────────────────────╯
╭─ Table Scan ───────────────────┚┖──────────────────────────────╮
│ Function: READ_PARQUET          
```

### TheLook DC x Category Margin Pareto
```text
╭─ Summary ───────────╮
│ Total Time: 0.0010s │
│ Data Read:  17.6 kB │
╰─────────────────────╯
╭─ Table Scan ───────────────────────────────────────────────────╮
│ Function: READ_PARQUET                                         │
│ Projections: dc_name, category, settled_items,                 │
│              net_settled_cm2_usd                               │
│ Total Files Read: 1                                            │
│ Filename(s):                                                   │
│ D:/Project/MarginLens/data/marts/thelook_return_pareto.parquet │
│ Row Groups Scanned: 1 / 1                                      │
│ 256 rows                                                   0µs │
╰────────────────────────────────────────────────────────────────╯

```
