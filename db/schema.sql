-- ============================================================
-- Crude Oil ETL Pipeline — Database Schema
-- ============================================================

-- ──────────────────────────────────────────────
-- 1. STAGING TABLE  (raw data lands here)
-- ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS stg_crude_oil_trades (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    trade_date      DATE NOT NULL,
    open_price      DECIMAL(12,4),
    high_price      DECIMAL(12,4),
    low_price       DECIMAL(12,4),
    close_price     DECIMAL(12,4),
    volume          BIGINT DEFAULT 0,
    source_file     VARCHAR(500) NOT NULL,
    loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    INDEX idx_stg_trade_date (trade_date),
    INDEX idx_stg_source_file (source_file)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ──────────────────────────────────────────────
-- 2. FACT: Daily OHLCV  (cleaned & deduplicated)
-- ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fact_daily_ohlcv (
    trade_date      DATE PRIMARY KEY,
    open_price      DECIMAL(12,4) NOT NULL,
    high_price      DECIMAL(12,4) NOT NULL,
    low_price       DECIMAL(12,4) NOT NULL,
    close_price     DECIMAL(12,4) NOT NULL,
    volume          BIGINT DEFAULT 0,
    source_file     VARCHAR(500),
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ──────────────────────────────────────────────
-- 3. FACT: Moving Averages
-- ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fact_moving_averages (
    trade_date      DATE PRIMARY KEY,
    close_price     DECIMAL(12,4),
    sma_7           DECIMAL(12,4),
    sma_20          DECIMAL(12,4),
    sma_50          DECIMAL(12,4),
    sma_200         DECIMAL(12,4),
    ema_12          DECIMAL(12,4),
    ema_26          DECIMAL(12,4),
    golden_cross    TINYINT(1) DEFAULT 0 COMMENT '1 if SMA50 > SMA200',
    death_cross     TINYINT(1) DEFAULT 0 COMMENT '1 if SMA50 < SMA200',
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ──────────────────────────────────────────────
-- 4. FACT: Daily Returns & Volatility
-- ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fact_daily_returns (
    trade_date          DATE PRIMARY KEY,
    close_price         DECIMAL(12,4),
    prev_close          DECIMAL(12,4),
    daily_return_pct    DECIMAL(10,6),
    cumulative_return   DECIMAL(12,6),
    rolling_vol_20d     DECIMAL(10,6) COMMENT '20-day rolling std dev of returns',
    vwap                DECIMAL(12,4) COMMENT 'Volume Weighted Average Price',
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ──────────────────────────────────────────────
-- 5. FACT: Trading Signals
-- ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fact_trading_signals (
    trade_date          DATE PRIMARY KEY,
    close_price         DECIMAL(12,4),
    signal_type         VARCHAR(50) COMMENT 'bullish_crossover, bearish_crossover, volume_spike, breakout_high, breakout_low',
    signal_strength     VARCHAR(20) DEFAULT 'neutral' COMMENT 'strong, moderate, weak, neutral',
    sma_cross_signal    VARCHAR(20) COMMENT 'golden_cross, death_cross, none',
    volume_spike        TINYINT(1) DEFAULT 0 COMMENT '1 if volume > 2x 20d avg',
    high_52w            DECIMAL(12,4),
    low_52w             DECIMAL(12,4),
    is_52w_high         TINYINT(1) DEFAULT 0,
    is_52w_low          TINYINT(1) DEFAULT 0,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ──────────────────────────────────────────────
-- 6. PIPELINE RUNS LOG
-- ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    started_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at        TIMESTAMP NULL,
    status          VARCHAR(20) DEFAULT 'running' COMMENT 'running, success, failed',
    files_processed INT DEFAULT 0,
    rows_loaded     INT DEFAULT 0,
    errors          TEXT,
    run_mode        VARCHAR(20) DEFAULT 'once' COMMENT 'once, watch'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
