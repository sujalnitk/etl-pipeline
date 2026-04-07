-- ============================================================
-- 01_clean_staging.sql
-- Clean and validate raw staging data
-- ============================================================

-- Remove rows with NULL close price (essential field)
DELETE FROM stg_crude_oil_trades
WHERE close_price IS NULL;

-- Remove rows with negative prices
DELETE FROM stg_crude_oil_trades
WHERE open_price < 0
   OR high_price < 0
   OR low_price < 0
   OR close_price < 0;

-- Fix logical inconsistencies: high should be >= open, close, low
-- and low should be <= open, close, high
-- If high < close, set high = close (etc.)
UPDATE stg_crude_oil_trades
SET high_price = GREATEST(
        COALESCE(open_price, 0),
        COALESCE(high_price, 0),
        COALESCE(low_price, 0),
        COALESCE(close_price, 0)
    )
WHERE high_price < close_price
   OR high_price < open_price
   OR high_price < low_price;

UPDATE stg_crude_oil_trades
SET low_price = LEAST(
        COALESCE(open_price, 999999),
        COALESCE(high_price, 999999),
        COALESCE(low_price, 999999),
        COALESCE(close_price, 999999)
    )
WHERE low_price > close_price
   OR low_price > open_price
   OR low_price > high_price;

-- Fill NULL open prices with close price (common in some data sources)
UPDATE stg_crude_oil_trades
SET open_price = close_price
WHERE open_price IS NULL;

-- Fill NULL high/low with close when missing
UPDATE stg_crude_oil_trades
SET high_price = close_price
WHERE high_price IS NULL;

UPDATE stg_crude_oil_trades
SET low_price = close_price
WHERE low_price IS NULL;
