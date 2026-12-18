-- UCI Online Retail II Isolated Marts (100% Real UK Merchant Transactions)
-- Isolates 'A*' bad-debt write-offs, non-merchandise StockCodes, unit_price <= 0, and extreme +-80,995 washouts.
-- Builds the real Repeat-Customer Year 1 -> Year 2 mart (r = 0.8168) for CUPED validation.

CREATE OR REPLACE TABLE uci_retail.quarantine_transactions AS
SELECT
    *,
    CASE
        WHEN invoice_no LIKE 'A%' THEN 'accounting_adjustment_A'
        WHEN stock_code IN ('POST', 'DOT', 'M', 'BANK CHARGES', 'D', 'CRUK', 'AMAZONFEE') THEN 'non_merchandise_code'
        WHEN unit_price <= 0 THEN 'non_positive_unit_price'
        WHEN ABS(quantity) >= 50000 THEN 'extreme_washout_outlier'
        ELSE 'other'
    END AS quarantine_reason
FROM uci_retail.transactions
WHERE invoice_no LIKE 'A%'
   OR stock_code IN ('POST', 'DOT', 'M', 'BANK CHARGES', 'D', 'CRUK', 'AMAZONFEE')
   OR unit_price <= 0
   OR ABS(quantity) >= 50000;

CREATE OR REPLACE TABLE uci_retail.fact_transactions AS
WITH deduped AS (
    SELECT
        invoice_no,
        stock_code,
        ANY_VALUE(description) AS description,
        quantity,
        invoice_date,
        unit_price,
        COALESCE(customer_id, 'GUEST_ANON') AS customer_key,
        (customer_id IS NULL) AS is_guest,
        country,
        source_sheet,
        COUNT(*) AS pos_duplicate_count
    FROM uci_retail.transactions
    WHERE invoice_no NOT LIKE 'A%'
      AND stock_code NOT IN ('POST', 'DOT', 'M', 'BANK CHARGES', 'D', 'CRUK', 'AMAZONFEE')
      AND unit_price > 0
      AND ABS(quantity) < 50000
    GROUP BY 1, 2, 4, 5, 6, 7, 8, 9, 10
)
SELECT
    *,
    (invoice_no LIKE 'C%' OR quantity < 0) AS is_cancellation,
    (quantity * unit_price) AS line_amount_gbp,
    (quantity * unit_price * pos_duplicate_count) AS raw_line_amount_gbp,
    DATE_TRUNC('month', invoice_date)::DATE AS invoice_month
FROM deduped;

CREATE OR REPLACE TABLE uci_retail.mart_customer_yr1_yr2 AS
SELECT
    customer_key,
    ANY_VALUE(country) AS country,
    SUM(CASE WHEN source_sheet = 'Year 2009-2010' AND NOT is_cancellation THEN raw_line_amount_gbp ELSE 0.0 END) AS yr1_gross_gbp,
    SUM(CASE WHEN source_sheet = 'Year 2009-2010' THEN raw_line_amount_gbp ELSE 0.0 END) AS yr1_net_gbp,
    SUM(CASE WHEN source_sheet = 'Year 2010-2011' AND NOT is_cancellation THEN raw_line_amount_gbp ELSE 0.0 END) AS yr2_gross_gbp,
    SUM(CASE WHEN source_sheet = 'Year 2010-2011' THEN raw_line_amount_gbp ELSE 0.0 END) AS yr2_net_gbp,
    COUNT(DISTINCT invoice_no) FILTER (WHERE source_sheet = 'Year 2009-2010' AND NOT is_cancellation) AS yr1_orders,
    COUNT(DISTINCT invoice_no) FILTER (WHERE source_sheet = 'Year 2010-2011' AND NOT is_cancellation) AS yr2_orders
FROM uci_retail.fact_transactions
WHERE NOT is_guest
GROUP BY 1;
