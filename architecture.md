# Crude Oil ETL Pipeline Architecture

This document describes the architecture of the Crude Oil ETL Pipeline, including the system components, their interactions, and the data flow.

## Architecture Flow Diagram

```mermaid
graph TD
    %% Define External & Storage Entities
    S3[AWS S3 Bucket<br>Crude Oil CSVs]
    Tracker[(SQLite<br>file_tracker.db)]
    LocalFile[Local File System<br>data/downloads/]
    MySQLStg[(MySQL Staging<br>stg_crude_oil_trades)]
    MySQLCore[(MySQL Core Tables<br>Transformations)]
    MySQLLogs[(MySQL Run Logs<br>pipeline_runs)]
    
    %% Define Processing Components
    Orchestrator((Pipeline<br>python pipeline.py))
    Downloader(S3 Downloader<br>extract.s3_downloader)
    Loader(MySQL Loader<br>load.mysql_loader)
    Transformer(SQL Transformer<br>transform.transformer)
    API(Flask API Layer<br>api/app.py)
    Client[Downstream Apps<br>Dashboard/Bot]

    %% Flow/Relationships
    Orchestrator -->|1. Triggers Polling| Downloader
    Orchestrator -->|2. Triggers Loading| Loader
    Orchestrator -->|3. Triggers Transform| Transformer
    Orchestrator -.->|Logs Execution| MySQLLogs

    S3 -->|Fetch Meta & Data| Downloader
    Downloader -->|Check ETag/State| Tracker
    Downloader -->|Save New/Updated CSV| LocalFile
    
    LocalFile -->|Read Batches| Loader
    Loader -->|Idempotent Batch Insert| MySQLStg
    Loader -->|Mark Loaded/Failed| Tracker

    Transformer -->|Reads from Staging| MySQLStg
    Transformer -->|Executes Sequentially<br>transform/sql/*.sql| MySQLCore
    MySQLStg --> MySQLCore

    API -->|Reads Data & Logs| MySQLCore
    Client -->|HTTP GET Requests| API
```

## Data Flow Description

The ETL pipeline operates in three main stages: **Extract**, **Load**, and **Transform**, managed by the main `pipeline.py` orchestrator. The orchestrator can run in a single-execution mode (`--once`) or a continuous polling mode (`--watch`). 

### 1. Extract Stage (S3 Downloader)
* **Polling:** The `S3Downloader` component continuously polls a configured AWS S3 bucket and prefix for crude oil CSV files.
* **State Tracking:** To avoid redundant downloads and handle updates, it uses a lightweight local SQLite database (`file_tracker.db`). It compares the `ETag` and `LastModified` timestamps of S3 objects against the tracker.
* **Downloading:** Only new or updated files are downloaded to the local `data/downloads/` directory. Their metadata is then inserted/updated in the SQLite tracker with a `pending` status.

### 2. Load Stage (MySQL Loader)
* **Parsing:** The `MySQLLoader` picks up the `pending` local CSV files, sniffs their dialects, normalizes header columns, and parses their data.
* **Validation:** Each row is validated (e.g., checking for unparseable dates or negative prices). Invalid rows are securely skipped and logged. 
* **Idempotent Ingestion:** For robust reload capability, the loader first safely deletes any existing rows in the MySQL `stg_crude_oil_trades` table associated with the current source file. This guarantees idempotent loads.
* **Batch Inserts:** It bulk inserts the validated data into the MySQL staging table and updates the SQLite tracker database marking the files as `loaded` or `failed`.

### 3. Transform Stage (SQL Transformer)
* **Execution:** The `Transformer` dynamically loads and sorts all `.sql` scripts located in the `transform/sql/` directory.
* **Transaction Safety:** It sequentially executes these SQL transformations on the imported data within the MySQL database, turning the unstructured staging data (`stg_crude_oil_trades`) into cleanly processed core/production tables.
* **Error Handling:** Each SQL script is tracked for performance (duration) and rows affected, continuing execution securely via transaction blocks.

### Pipeline Orchestration & Logging
The main `pipeline.py` initiates this ETL cycle sequentially. Alongside execution, it continuously writes tracking data into a dedicated `pipeline_runs` table within MySQL containing status, success counts, durations, and extensive runtime error logs.
