-- ============================================================
-- 02_daily_ohlcv.sql
-- Deduplicate staging data into one clean row per trade date.
-- When multiple source files provide data for the same date,
-- the most recently loaded file wins.
-- ============================================================

-- Use REPLACE INTO to upsert (trade_date is PK)
REPLACE INTO fact_daily_ohlcv (
    trade_date, open_price, high_price, low_price, close_price, volume, source_file
)
SELECT
    s.trade_date,
    s.open_price,
    s.high_price,
    s.low_price,
    s.close_price,
    s.volume,
    s.source_file
FROM stg_crude_oil_trades s
INNER JOIN (
    -- For each trade_date, pick the row from the most recently loaded file
    -- and if there are duplicates within the same file, pick the latest id
    SELECT trade_date, MAX(id) AS max_id
    FROM stg_crude_oil_trades
    GROUP BY trade_date
) latest ON s.id = latest.max_id;
