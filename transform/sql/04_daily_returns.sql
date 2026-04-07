-- ============================================================
-- 04_daily_returns.sql
-- Calculate daily returns, cumulative returns, rolling volatility,
-- and VWAP (Volume Weighted Average Price).
-- ============================================================

TRUNCATE TABLE fact_daily_returns;

INSERT INTO fact_daily_returns (
    trade_date, close_price, prev_close,
    daily_return_pct, cumulative_return,
    rolling_vol_20d, vwap
)
SELECT
    t.trade_date,
    t.close_price,

    -- Previous close
    LAG(t.close_price, 1) OVER (ORDER BY t.trade_date) AS prev_close,

    -- Daily return %
    ROUND(
        (t.close_price - LAG(t.close_price, 1) OVER (ORDER BY t.trade_date))
        / NULLIF(LAG(t.close_price, 1) OVER (ORDER BY t.trade_date), 0)
        * 100,
        6
    ) AS daily_return_pct,

    -- Cumulative return from first date
    ROUND(
        (t.close_price - FIRST_VALUE(t.close_price) OVER (ORDER BY t.trade_date))
        / NULLIF(FIRST_VALUE(t.close_price) OVER (ORDER BY t.trade_date), 0)
        * 100,
        6
    ) AS cumulative_return,

    -- 20-day rolling volatility (std dev of daily returns)
    -- Using the formula: STDDEV of daily return % over trailing 20 days
    ROUND(
        STDDEV(
            (t.close_price - LAG(t.close_price, 1) OVER (ORDER BY t.trade_date))
            / NULLIF(LAG(t.close_price, 1) OVER (ORDER BY t.trade_date), 0)
            * 100
        ) OVER (ORDER BY t.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW),
        6
    ) AS rolling_vol_20d,

    -- VWAP: cumulative (price * volume) / cumulative volume over trailing 20 days
    ROUND(
        SUM(
            ((t.high_price + t.low_price + t.close_price) / 3) * t.volume
        ) OVER (ORDER BY t.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
        / NULLIF(
            SUM(t.volume) OVER (ORDER BY t.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW),
            0
        ),
        4
    ) AS vwap

FROM fact_daily_ohlcv t
ORDER BY t.trade_date;
