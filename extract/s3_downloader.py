"""
S3 Downloader — Monitors an S3 bucket for new/updated crude oil CSV files.

Uses a local SQLite database to track file metadata (ETag, LastModified)
so that only new or changed files are downloaded on each poll cycle.
"""

import logging
import sqlite3
import time
from pathlib import Path
from typing import List, Optional

import boto3
from botocore.exceptions import ClientError, EndpointConnectionError

from config.settings import Settings

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# File Tracker (SQLite)
# ──────────────────────────────────────────────

TRACKER_DB = "file_tracker.db"

TRACKER_DDL = """
CREATE TABLE IF NOT EXISTS tracked_files (
    s3_key          TEXT PRIMARY KEY,
    etag            TEXT NOT NULL,
    last_modified   TEXT NOT NULL,
    file_size       INTEGER,
    local_path      TEXT,
    status          TEXT DEFAULT 'pending',
    updated_at      TEXT DEFAULT (datetime('now'))
);
"""


class FileTracker:
    """Lightweight SQLite tracker for S3 file state."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.conn = sqlite3.connect(str(db_path))
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute(TRACKER_DDL)
        self.conn.commit()

    def get_file_state(self, s3_key: str) -> Optional[dict]:
        """Return saved state for a file, or None if never seen."""
        cur = self.conn.execute(
            "SELECT etag, last_modified, status FROM tracked_files WHERE s3_key = ?",
            (s3_key,),
        )
        row = cur.fetchone()
        if row:
            return {"etag": row[0], "last_modified": row[1], "status": row[2]}
        return None

    def upsert(self, s3_key: str, etag: str, last_modified: str,
               file_size: int, local_path: str, status: str = "pending"):
        """Insert or update tracking record."""
        self.conn.execute(
            """
            INSERT INTO tracked_files (s3_key, etag, last_modified, file_size, local_path, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(s3_key) DO UPDATE SET
                etag = excluded.etag,
                last_modified = excluded.last_modified,
                file_size = excluded.file_size,
                local_path = excluded.local_path,
                status = excluded.status,
                updated_at = datetime('now')
            """,
            (s3_key, etag, last_modified, file_size, local_path, status),
        )
        self.conn.commit()

    def mark_status(self, s3_key: str, status: str):
        """Update status of a tracked file (pending, loaded, failed)."""
        self.conn.execute(
            "UPDATE tracked_files SET status = ?, updated_at = datetime('now') WHERE s3_key = ?",
            (status, s3_key),
        )
        self.conn.commit()

    def get_pending_files(self) -> List[dict]:
        """Return all files with status = 'pending'."""
        cur = self.conn.execute(
            "SELECT s3_key, local_path FROM tracked_files WHERE status = 'pending'"
        )
        return [{"s3_key": row[0], "local_path": row[1]} for row in cur.fetchall()]

    def close(self):
        self.conn.close()


# ──────────────────────────────────────────────
# S3 Downloader
# ──────────────────────────────────────────────

class S3Downloader:
    """
    Polls an S3 bucket/prefix for CSV files.
    Downloads new or updated files based on ETag comparison.
    """

    MAX_RETRIES = 3
    RETRY_BASE_DELAY = 2  # seconds

    def __init__(self, settings: Settings):
        self.settings = settings
        self.s3 = boto3.client(
            "s3",
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            region_name=settings.aws_region,
        )
        self.bucket = settings.s3_bucket_name
        self.prefix = settings.s3_prefix
        self.download_dir = settings.download_dir

        # Tracker lives alongside the download dir
        tracker_path = Path(settings.download_dir).parent / TRACKER_DB
        self.tracker = FileTracker(tracker_path)

    def poll(self) -> List[dict]:
        """
        Scan S3 for new/updated files. Download them and return list of
        dicts: [{"s3_key": ..., "local_path": ...}, ...]
        """
        logger.info(f"Polling s3://{self.bucket}/{self.prefix} for changes...")
        new_files = []

        try:
            paginator = self.s3.get_paginator("list_objects_v2")
            page_iter = paginator.paginate(Bucket=self.bucket, Prefix=self.prefix)

            for page in page_iter:
                contents = page.get("Contents", [])
                for obj in contents:
                    s3_key = obj["Key"]

                    # Skip directories / non-CSV files
                    if s3_key.endswith("/"):
                        continue
                    if not s3_key.lower().endswith(".csv"):
                        logger.debug(f"Skipping non-CSV file: {s3_key}")
                        continue

                    etag = obj["ETag"].strip('"')
                    last_modified = obj["LastModified"].isoformat()
                    file_size = obj["Size"]

                    # Check against tracker
                    existing = self.tracker.get_file_state(s3_key)

                    if existing is None:
                        logger.info(f"[NEW] {s3_key} (size={file_size})")
                    elif existing["etag"] != etag:
                        logger.info(
                            f"[UPDATED] {s3_key} "
                            f"(old_etag={existing['etag'][:8]}..., new_etag={etag[:8]}...)"
                        )
                    else:
                        # File unchanged — skip
                        continue

                    # Download the file
                    local_path = self._download_with_retry(s3_key, file_size)
                    if local_path:
                        self.tracker.upsert(
                            s3_key, etag, last_modified, file_size,
                            str(local_path), status="pending"
                        )
                        new_files.append({
                            "s3_key": s3_key,
                            "local_path": str(local_path),
                        })

        except EndpointConnectionError:
            logger.error("Cannot connect to AWS S3. Check your network and AWS credentials.")
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            if error_code == "NoSuchBucket":
                logger.error(f"Bucket '{self.bucket}' does not exist.")
            elif error_code == "AccessDenied":
                logger.error(f"Access denied to bucket '{self.bucket}'. Check IAM permissions.")
            else:
                logger.error(f"S3 ClientError: {e}")
        except Exception as e:
            logger.error(f"Unexpected error during S3 poll: {e}", exc_info=True)

        if new_files:
            logger.info(f"Downloaded {len(new_files)} new/updated file(s).")
        else:
            logger.info("No new or updated files found.")

        return new_files

    def _download_with_retry(self, s3_key: str, expected_size: int) -> Optional[Path]:
        """Download a single file from S3 with retry logic."""
        # Build local path preserving S3 key structure
        local_path = self.download_dir / s3_key
        local_path.parent.mkdir(parents=True, exist_ok=True)

        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                logger.debug(f"Downloading {s3_key} (attempt {attempt}/{self.MAX_RETRIES})")
                self.s3.download_file(self.bucket, s3_key, str(local_path))

                # Verify file size
                actual_size = local_path.stat().st_size
                if actual_size != expected_size:
                    logger.warning(
                        f"Size mismatch for {s3_key}: "
                        f"expected={expected_size}, actual={actual_size}"
                    )
                    if attempt < self.MAX_RETRIES:
                        continue
                    else:
                        logger.error(f"Size mismatch persists after {self.MAX_RETRIES} retries.")
                        self.tracker.upsert(
                            s3_key, "", "", expected_size, str(local_path), status="failed"
                        )
                        return None

                return local_path

            except ClientError as e:
                logger.warning(f"Download failed for {s3_key}: {e}")
            except Exception as e:
                logger.warning(f"Unexpected download error for {s3_key}: {e}")

            if attempt < self.MAX_RETRIES:
                delay = self.RETRY_BASE_DELAY ** attempt
                logger.info(f"Retrying in {delay}s...")
                time.sleep(delay)

        logger.error(f"Failed to download {s3_key} after {self.MAX_RETRIES} retries.")
        self.tracker.upsert(s3_key, "", "", expected_size, str(local_path), status="failed")
        return None

    def get_pending_files(self) -> List[dict]:
        """Return files that were downloaded but not yet loaded into MySQL."""
        return self.tracker.get_pending_files()

    def mark_loaded(self, s3_key: str):
        """Mark a file as successfully loaded."""
        self.tracker.mark_status(s3_key, "loaded")

    def mark_failed(self, s3_key: str):
        """Mark a file as failed during loading."""
        self.tracker.mark_status(s3_key, "failed")

    def close(self):
        self.tracker.close()
