#!/usr/bin/env python3
"""
Crude Oil ETL Pipeline — Main Orchestrator

Modes:
    python pipeline.py --once     Run a single extract→load→transform cycle
    python pipeline.py --watch    Continuous polling loop

Usage:
    # First time: copy .env.example → .env and fill in credentials
    cp .env.example .env

    # Single run
    python pipeline.py --once

    # Continuous watch (polls S3 every POLL_INTERVAL_SECONDS)
    python pipeline.py --watch
"""

import argparse
import logging
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

# ── Project imports ──────────────────────────────────
from config.settings import load_settings, PROJECT_ROOT
from db.connection import DatabaseManager
from extract.s3_downloader import S3Downloader
from load.mysql_loader import MySQLLoader
from transform.transformer import Transformer


# ──────────────────────────────────────────────
# Logging setup
# ──────────────────────────────────────────────

def setup_logging(level: str = "INFO"):
    """Configure logging to console and file."""
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / f"pipeline_{datetime.now().strftime('%Y%m%d')}.log"

    fmt = "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    # Root logger
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(fmt, datefmt=datefmt))

    # File handler (detailed)
    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))

    root.addHandler(console)
    root.addHandler(file_handler)


logger = logging.getLogger("pipeline")


# ──────────────────────────────────────────────
# Pipeline runner
# ──────────────────────────────────────────────

class Pipeline:
    """Orchestrates the full ETL cycle."""

    def __init__(self):
        self.settings = load_settings()
        setup_logging(self.settings.log_level)

        self.db = DatabaseManager(self.settings)
        self.downloader = S3Downloader(self.settings)
        self.loader = MySQLLoader(self.db, self.settings)
        self.transformer = Transformer(self.db)

        self._running = True

    def initialize(self):
        """Set up database and schema."""
        logger.info("=" * 60)
        logger.info("CRUDE OIL ETL PIPELINE — Initializing")
        logger.info("=" * 60)

        self.db.ensure_database_exists()
        self.db.initialize_schema()
        logger.info("Initialization complete.\n")

    def run_cycle(self) -> dict:
        """
        Execute one full ETL cycle: Extract → Load → Transform.
        Returns a summary dict for the pipeline_runs table.
        """
        run_summary = {
            "started_at": datetime.now(),
            "files_processed": 0,
            "rows_loaded": 0,
            "status": "running",
            "errors": [],
        }

        # Log pipeline run start
        run_id = self._log_run_start()

        try:
            # ── EXTRACT ──────────────────────────────────
            logger.info("─── STAGE 1: EXTRACT (S3 Download) ───")
            new_files = self.downloader.poll()

            # Also pick up any previously downloaded but not-yet-loaded files
            pending = self.downloader.get_pending_files()
            all_files = {f["s3_key"]: f for f in pending}  # deduplicate
            for f in new_files:
                all_files[f["s3_key"]] = f
            files_to_load = list(all_files.values())

            if not files_to_load:
                logger.info("No files to process. Pipeline cycle complete.\n")
                run_summary["status"] = "success"
                self._log_run_end(run_id, run_summary)
                return run_summary

            run_summary["files_processed"] = len(files_to_load)

            # ── LOAD ─────────────────────────────────────
            logger.info(f"─── STAGE 2: LOAD ({len(files_to_load)} file(s)) ───")
            load_results = self.loader.load_multiple(files_to_load)

            for result in load_results:
                run_summary["rows_loaded"] += result["rows_inserted"]
                if result["errors"]:
                    run_summary["errors"].extend(result["errors"])

                # Mark file status in tracker
                s3_key = result["file"]
                if not result["errors"]:
                    self.downloader.mark_loaded(s3_key)
                else:
                    self.downloader.mark_failed(s3_key)

            # ── TRANSFORM ────────────────────────────────
            logger.info("─── STAGE 3: TRANSFORM (SQL) ───")
            transform_summary = self.transformer.run_all()

            if transform_summary["failed"] > 0:
                for detail in transform_summary["details"]:
                    if detail["error"]:
                        run_summary["errors"].append(
                            f"{detail['file']}: {detail['error']}"
                        )

            # ── DONE ─────────────────────────────────────
            run_summary["status"] = "success" if not run_summary["errors"] else "partial"
            logger.info(
                f"Pipeline cycle complete: "
                f"{run_summary['files_processed']} files, "
                f"{run_summary['rows_loaded']} rows loaded, "
                f"{len(run_summary['errors'])} error(s)."
            )

        except Exception as e:
            run_summary["status"] = "failed"
            run_summary["errors"].append(str(e))
            logger.error(f"Pipeline cycle failed: {e}", exc_info=True)

        self._log_run_end(run_id, run_summary)
        return run_summary

    def run_once(self):
        """Single pipeline run."""
        self.initialize()
        summary = self.run_cycle()
        self.shutdown()
        return summary

    def run_watch(self):
        """Continuous polling loop."""
        self.initialize()

        # Graceful shutdown on Ctrl+C
        def _signal_handler(sig, frame):
            logger.info("\nShutdown signal received. Stopping pipeline...")
            self._running = False

        signal.signal(signal.SIGINT, _signal_handler)
        signal.signal(signal.SIGTERM, _signal_handler)

        logger.info(
            f"Watch mode: Polling every {self.settings.poll_interval_seconds}s "
            f"(Ctrl+C to stop)\n"
        )

        while self._running:
            try:
                self.run_cycle()
            except Exception as e:
                logger.error(f"Error in watch cycle: {e}", exc_info=True)

            if self._running:
                logger.info(
                    f"Next poll in {self.settings.poll_interval_seconds}s...\n"
                )
                # Sleep in small increments for responsive shutdown
                for _ in range(self.settings.poll_interval_seconds):
                    if not self._running:
                        break
                    time.sleep(1)

        self.shutdown()

    def shutdown(self):
        """Clean up resources."""
        logger.info("Shutting down pipeline...")
        self.downloader.close()
        logger.info("Pipeline shut down cleanly.")

    # ── Pipeline run logging ─────────────────────────

    def _log_run_start(self) -> int:
        """Insert a pipeline_runs record and return the run_id."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO pipeline_runs (status, run_mode) VALUES (%s, %s)",
                    ("running", "once"),
                )
                run_id = cursor.lastrowid
                cursor.close()
                return run_id
        except Exception as e:
            logger.warning(f"Could not log run start: {e}")
            return -1

    def _log_run_end(self, run_id: int, summary: dict):
        """Update the pipeline_runs record with final status."""
        if run_id < 0:
            return
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE pipeline_runs
                    SET ended_at = NOW(),
                        status = %s,
                        files_processed = %s,
                        rows_loaded = %s,
                        errors = %s
                    WHERE run_id = %s
                    """,
                    (
                        summary["status"],
                        summary["files_processed"],
                        summary["rows_loaded"],
                        "\n".join(summary["errors"]) if summary["errors"] else None,
                        run_id,
                    ),
                )
                cursor.close()
        except Exception as e:
            logger.warning(f"Could not log run end: {e}")


# ──────────────────────────────────────────────
# CLI entry point
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Crude Oil ETL Pipeline — S3 → MySQL",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python pipeline.py --once     Single ETL cycle
  python pipeline.py --watch    Continuous polling

Setup:
  1. Copy .env.example → .env
  2. Fill in AWS & MySQL credentials
  3. Run: python pipeline.py --once
        """,
    )

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--once",
        action="store_true",
        help="Run a single extract → load → transform cycle",
    )
    mode.add_argument(
        "--watch",
        action="store_true",
        help="Continuously poll S3 for new/updated files",
    )

    args = parser.parse_args()
    pipeline = Pipeline()

    if args.once:
        pipeline.run_once()
    elif args.watch:
        pipeline.run_watch()


if __name__ == "__main__":
    main()
