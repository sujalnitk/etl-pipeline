# Crude Oil ETL Pipeline

A robust Python + SQL ETL pipeline that monitors an S3 bucket for crude oil trading data (CSV), downloads new/updated files, ingests them into MySQL, and applies analytical transformations.

## Architecture

```
S3 Bucket (CSV files)
       │
       ▼
┌──────────────┐
│   EXTRACT    │  Poll S3, detect new/updated files (ETag tracking)
│  s3_downloader│  Download to local data/downloads/
└──────┬───────┘
       │
       ▼
┌──────────────┐
│     LOAD     │  Parse CSV, validate, batch insert into staging table
│ mysql_loader │  Idempotent: re-upload same file = clean reload
└──────┬───────┘
       │
       ▼
┌──────────────┐
│  TRANSFORM   │  5 SQL scripts executed in order:
│  transformer │  1. Clean staging data
└──────────────┘  2. Deduplicate → fact_daily_ohlcv
                  3. Moving averages (SMA 7/20/50/200, EMA 12/26)
                  4. Daily returns, volatility, VWAP
                  5. Trading signals (crossovers, volume spikes, breakouts)
```

## Quick Start

### 1. Prerequisites
- Python 3.9+
- MySQL 8.0+
- AWS account with S3 access

### 2. Setup

```bash
# Clone and enter the project
cd etl-project

# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your AWS and MySQL credentials
```

### 3. Run

```bash
# Single ETL cycle
python pipeline.py --once

# Continuous monitoring (polls every 60s by default)
python pipeline.py --watch
```

## Configuration

All settings are in `.env`:

| Variable | Default | Description |
|---|---|---|
| `AWS_ACCESS_KEY_ID` | — | AWS access key |
| `AWS_SECRET_ACCESS_KEY` | — | AWS secret key |
| `AWS_REGION` | `us-east-1` | AWS region |
| `S3_BUCKET_NAME` | — | S3 bucket to monitor |
| `S3_PREFIX` | `""` | S3 prefix/folder filter |
| `MYSQL_HOST` | `localhost` | MySQL host |
| `MYSQL_PORT` | `3306` | MySQL port |
| `MYSQL_USER` | — | MySQL username |
| `MYSQL_PASSWORD` | — | MySQL password |
| `MYSQL_DATABASE` | `crude_oil_etl` | Database name |
| `POLL_INTERVAL_SECONDS` | `60` | Polling interval in watch mode |
| `BATCH_SIZE` | `1000` | Rows per batch insert |
| `LOG_LEVEL` | `INFO` | Logging level |

## Expected CSV Format

The pipeline expects CSV files with these columns (flexible naming):

```csv
Date,Open,High,Low,Close,Volume
2026-04-01,85.50,86.20,85.10,85.90,150000
2026-04-02,85.90,86.50,85.80,86.35,145000
```

Supported column name variations: `date`/`trade_date`/`datetime`, `open`/`open_price`, etc.

## Output Tables

| Table | Description |
|---|---|
| `stg_crude_oil_trades` | Raw staging data with source file tracking |
| `fact_daily_ohlcv` | Cleaned, deduplicated daily OHLCV |
| `fact_moving_averages` | SMA (7/20/50/200d), EMA (12/26d), golden/death cross |
| `fact_daily_returns` | Daily returns %, cumulative returns, 20d volatility, VWAP |
| `fact_trading_signals` | Crossover signals, volume spikes, 52-week breakouts |
| `pipeline_runs` | Pipeline execution log |

## How File Updates Are Handled

1. Each file's **ETag** (S3 hash) is tracked in a local SQLite database
2. On each poll, the pipeline compares current ETags with stored ones
3. If a file's ETag has changed → re-download and re-load
4. Old staging rows from that file are deleted before re-inserting (idempotent)
5. Transformations re-run to reflect updated data

## Logging

- Console: INFO level
- File: DEBUG level → `logs/pipeline_YYYYMMDD.log`
- Pipeline runs also logged to `pipeline_runs` MySQL table

## Project Structure

```
etl-project/
├── config/settings.py        # Configuration (reads .env)
├── extract/s3_downloader.py  # S3 monitor + downloader
├── load/mysql_loader.py      # CSV → MySQL ingestion
├── transform/
│   ├── transformer.py        # SQL script executor
│   └── sql/                  # Transformation scripts (01-05)
├── db/
│   ├── connection.py         # MySQL connection pool
│   └── schema.sql            # Table definitions
├── pipeline.py               # Main orchestrator
├── .env.example              # Config template
└── requirements.txt          # Python dependencies
```
