-- ============================================================
-- 05_trading_signals.sql
-- Generate trading signals:
--   - SMA crossover (golden cross / death cross)
--   - Volume spike detection (>2x 20-day avg volume)
--   - 52-week high/low breakout
-- ============================================================

TRUNCATE TABLE fact_trading_signals;

INSERT INTO fact_trading_signals (
    trade_date, close_price,
    signal_type, signal_strength, sma_cross_signal,
    volume_spike,
    high_52w, low_52w,
    is_52w_high, is_52w_low
)
SELECT
    o.trade_date,
    o.close_price,

    -- Composite signal type
    CASE
        WHEN ma.golden_cross = 1
             AND o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 'bullish_crossover'

        WHEN ma.death_cross = 1
             AND o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 'bearish_crossover'

        WHEN o.close_price = MAX(o.close_price) OVER (ORDER BY o.trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW)
        THEN 'breakout_high'

        WHEN o.close_price = MIN(o.close_price) OVER (ORDER BY o.trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW)
        THEN 'breakout_low'

        WHEN o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 'volume_spike'

        ELSE 'neutral'
    END AS signal_type,

    -- Signal strength
    CASE
        WHEN ma.golden_cross = 1
             AND o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 'strong'

        WHEN ma.death_cross = 1
             AND o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 'strong'

        WHEN ma.golden_cross = 1 OR ma.death_cross = 1
        THEN 'moderate'

        WHEN o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 'moderate'

        ELSE 'neutral'
    END AS signal_strength,

    -- SMA crossover signal
    CASE
        WHEN ma.golden_cross = 1 THEN 'golden_cross'
        WHEN ma.death_cross = 1 THEN 'death_cross'
        ELSE 'none'
    END AS sma_cross_signal,

    -- Volume spike flag
    CASE
        WHEN o.volume > 2 * AVG(o.volume) OVER (ORDER BY o.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
        THEN 1
        ELSE 0
    END AS volume_spike,

    -- 52-week (252 trading days) high and low
    MAX(o.close_price) OVER (
        ORDER BY o.trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW
    ) AS high_52w,

    MIN(o.close_price) OVER (
        ORDER BY o.trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW
    ) AS low_52w,

    -- Is at 52-week high?
    CASE
        WHEN o.close_price = MAX(o.close_price) OVER (
            ORDER BY o.trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW
        ) THEN 1
        ELSE 0
    END AS is_52w_high,

    -- Is at 52-week low?
    CASE
        WHEN o.close_price = MIN(o.close_price) OVER (
            ORDER BY o.trade_date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW
        ) THEN 1
        ELSE 0
    END AS is_52w_low

FROM fact_daily_ohlcv o
LEFT JOIN fact_moving_averages ma ON o.trade_date = ma.trade_date
ORDER BY o.trade_date;
