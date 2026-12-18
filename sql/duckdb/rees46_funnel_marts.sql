-- REES46 Multi-Category Store Isolated Clickstream & 30-Min Sessionization Marts (100% Real)
-- Solves: price <= 0 quarantine, NULL category/brand bucketing, same-second event ties,
-- 30-min inactivity gap splitting, bot sessions (>100 events), and Express Checkout (purchase without cart).

CREATE OR REPLACE TABLE rees46.quarantine_events AS
SELECT *, 'non_positive_price' AS quarantine_reason
FROM rees46.events
WHERE price <= 0 OR price IS NULL;

CREATE OR REPLACE TABLE rees46.clean_events AS
SELECT
    event_time,
    event_type,
    product_id,
    category_id,
    COALESCE(NULLIF(category_code, ''), 'uncategorized') AS category_code_clean,
    COALESCE(NULLIF(SPLIT_PART(category_code, '.', 1), ''), 'uncategorized') AS category_l1,
    COALESCE(NULLIF(brand, ''), 'unbranded') AS brand_clean,
    price,
    user_id,
    user_session,
    CASE event_type
        WHEN 'view' THEN 1
        WHEN 'cart' THEN 2
        WHEN 'purchase' THEN 3
        ELSE 9
    END AS step_rank
FROM rees46.events
WHERE price > 0 AND user_session IS NOT NULL AND TRIM(user_session) <> '';

CREATE OR REPLACE TABLE rees46.fact_sessions AS
WITH bounds AS (
    SELECT MIN(event_time) AS min_ts, MAX(event_time) AS max_ts FROM rees46.clean_events
),
ordered AS (
    SELECT
        *,
        LAG(event_time) OVER (
            PARTITION BY user_session
            ORDER BY event_time ASC, step_rank ASC, product_id ASC
        ) AS prev_event_time
    FROM rees46.clean_events
),
flagged AS (
    SELECT
        *,
        SUM(
            CASE
                WHEN prev_event_time IS NULL THEN 0
                WHEN DATE_DIFF('second', prev_event_time, event_time) > 1800 THEN 1
                ELSE 0
            END
        ) OVER (
            PARTITION BY user_session
            ORDER BY event_time ASC, step_rank ASC, product_id ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS subsession_idx
    FROM ordered
),
sessionized AS (
    SELECT
        *,
        user_session || '#' || CAST(subsession_idx AS VARCHAR) AS session_key,
        ROW_NUMBER() OVER (
            PARTITION BY user_session, subsession_idx
            ORDER BY event_time ASC, step_rank ASC, product_id ASC
        ) AS event_seq
    FROM flagged
),
sess_agg AS (
    SELECT
        session_key,
        ANY_VALUE(user_session) AS raw_user_session,
        MIN(event_time) AS session_start_utc,
        MAX(event_time) AS session_end_utc,
        DATE_TRUNC('hour', MIN(event_time) AT TIME ZONE 'UTC') AS session_hour_utc,
        COUNT(*) AS total_events,
        COUNT(DISTINCT user_id) AS distinct_users_in_session,
        COUNT(*) FILTER (WHERE event_type = 'view') AS view_events,
        COUNT(*) FILTER (WHERE event_type = 'cart') AS cart_events,
        COUNT(*) FILTER (WHERE event_type = 'purchase') AS purchase_events,
        MIN(event_seq) FILTER (WHERE event_type = 'view') AS first_view_seq,
        MIN(event_seq) FILTER (WHERE event_type = 'cart') AS first_cart_seq,
        MAX(event_seq) FILTER (WHERE event_type = 'purchase') AS last_purchase_seq,
        ARG_MAX(category_l1, CASE WHEN event_type IN ('purchase', 'cart') THEN 2 ELSE 1 END) AS primary_category_l1,
        SUM(price) FILTER (WHERE event_type = 'purchase') AS purchase_gmv_usd,
        AVG(price) FILTER (WHERE event_type = 'view') AS avg_viewed_price_usd
    FROM sessionized
    GROUP BY 1
)
SELECT
    s.*,
    (s.total_events > 100) AS is_bot_session,
    (s.session_start_utc < b.min_ts + INTERVAL '30 minutes'
     OR s.session_end_utc > b.max_ts - INTERVAL '30 minutes') AS is_edge_truncated,
    (s.view_events > 0) AS has_view,
    (s.view_events > 0 AND s.cart_events > 0 AND s.first_cart_seq > s.first_view_seq) AS has_cart_after_view,
    (s.view_events > 0 AND s.cart_events > 0 AND s.purchase_events > 0
     AND s.first_cart_seq > s.first_view_seq AND s.last_purchase_seq > s.first_cart_seq) AS has_purchase_after_cart,
    (s.purchase_events > 0 AND s.cart_events = 0) AS has_express_purchase,
    (s.purchase_events > 0 AND s.cart_events > 0
     AND NOT (s.view_events > 0 AND s.first_cart_seq > s.first_view_seq AND s.last_purchase_seq > s.first_cart_seq)) AS has_cart_after_purchase_edge,
    (s.purchase_events > 0) AS has_any_purchase
FROM sess_agg s
CROSS JOIN bounds b;

CREATE OR REPLACE TABLE rees46.mart_funnel_summary AS
SELECT
    session_hour_utc,
    primary_category_l1 AS category_l1,
    is_bot_session,
    is_edge_truncated,
    COUNT(*) AS total_sessions,
    COUNT(*) FILTER (WHERE has_view) AS view_sessions,
    COUNT(*) FILTER (WHERE has_cart_after_view) AS cart_after_view_sessions,
    COUNT(*) FILTER (WHERE has_purchase_after_cart) AS purchase_after_cart_sessions,
    COUNT(*) FILTER (WHERE has_express_purchase) AS express_purchase_sessions,
    COUNT(*) FILTER (WHERE has_cart_after_purchase_edge) AS edge_direct_purchase_sessions,
    COUNT(*) FILTER (WHERE has_any_purchase) AS total_purchasing_sessions,
    COALESCE(SUM(purchase_gmv_usd), 0.0) AS total_purchase_gmv_usd
FROM rees46.fact_sessions
GROUP BY 1, 2, 3, 4;
