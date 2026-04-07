"""
MySQL Loader — Ingests downloaded CSV files into the staging table.

Features:
- Batch inserts for performance
- Data validation before insertion
- Upsert-safe: deletes old rows from same source file before re-insert
  (handles file updates idempotently)
- Detailed row-level logging
"""

import csv
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

from mysql.connector import Error as MySQLError

from db.connection import DatabaseManager
from config.settings import Settings

logger = logging.getLogger(__name__)


class MySQLLoader:
    """Loads crude oil CSV data into MySQL staging table."""

    INSERT_SQL = """
        INSERT INTO stg_crude_oil_trades
            (trade_date, open_price, high_price, low_price, close_price, volume, source_file)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """

    DELETE_SOURCE_SQL = """
        DELETE FROM stg_crude_oil_trades WHERE source_file = %s
    """

    def __init__(self, db_manager: DatabaseManager, settings: Settings):
        self.db = db_manager
        self.batch_size = settings.batch_size

    def load_file(self, file_path: str, source_key: str) -> dict:
        """
        Load a single CSV file into the staging table.
        Returns a dict with load statistics.

        Args:
            file_path: Local path to the CSV file
            source_key: S3 key (used as source_file identifier)
        """
        stats = {
            "file": source_key,
            "rows_read": 0,
            "rows_inserted": 0,
            "rows_skipped": 0,
            "errors": [],
        }

        path = Path(file_path)
        if not path.exists():
            stats["errors"].append(f"File not found: {file_path}")
            logger.error(f"File not found: {file_path}")
            return stats

        logger.info(f"Loading file: {source_key}")

        # Parse CSV rows
        rows = self._parse_csv(path, source_key, stats)

        if not rows:
            logger.warning(f"No valid rows parsed from {source_key}")
            return stats

        # Upsert: delete old rows from this source, then batch insert
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()

                # Delete old data from same source file (idempotent reload)
                cursor.execute(self.DELETE_SOURCE_SQL, (source_key,))
                deleted = cursor.rowcount
                if deleted > 0:
                    logger.info(f"Deleted {deleted} old rows from source: {source_key}")

                # Batch insert
                for i in range(0, len(rows), self.batch_size):
                    batch = rows[i : i + self.batch_size]
                    cursor.executemany(self.INSERT_SQL, batch)
                    stats["rows_inserted"] += len(batch)

                cursor.close()

            logger.info(
                f"Loaded {stats['rows_inserted']} rows from {source_key} "
                f"({stats['rows_skipped']} skipped)"
            )

        except MySQLError as e:
            stats["errors"].append(str(e))
            logger.error(f"MySQL error loading {source_key}: {e}")

        return stats

    def _parse_csv(self, path: Path, source_key: str, stats: dict) -> List[Tuple]:
        """
        Parse a CSV file and return validated rows as tuples.
        Handles multiple common CSV formats.
        """
        rows = []

        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                # Sniff the dialect
                sample = f.read(4096)
                f.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample)
                except csv.Error:
                    dialect = csv.excel

                reader = csv.DictReader(f, dialect=dialect)

                # Normalize header names (lowercase, strip whitespace)
                if reader.fieldnames:
                    reader.fieldnames = [
                        name.strip().lower().replace(" ", "_") for name in reader.fieldnames
                    ]

                for i, row in enumerate(reader, start=1):
                    stats["rows_read"] += 1
                    parsed = self._parse_row(row, i, source_key)
                    if parsed:
                        rows.append(parsed)
                    else:
                        stats["rows_skipped"] += 1

        except Exception as e:
            stats["errors"].append(f"CSV parse error: {e}")
            logger.error(f"Error parsing {path}: {e}")

        return rows

    def _parse_row(self, row: dict, line_num: int, source_key: str):
        """
        Parse and validate a single CSV row.
        Returns a tuple for insertion or None if invalid.
        """
        try:
            # Find the date column (flexible naming)
            trade_date = self._extract_field(row, ["date", "trade_date", "datetime", "time", "timestamp"])
            if not trade_date:
                logger.debug(f"Line {line_num}: Missing date field")
                return None

            # Parse date (handle multiple formats)
            trade_date = self._parse_date(trade_date)
            if not trade_date:
                logger.debug(f"Line {line_num}: Unparseable date")
                return None

            # Extract price fields
            open_price = self._to_decimal(
                self._extract_field(row, ["open", "open_price", "open_p"])
            )
            high_price = self._to_decimal(
                self._extract_field(row, ["high", "high_price", "high_p"])
            )
            low_price = self._to_decimal(
                self._extract_field(row, ["low", "low_price", "low_p"])
            )
            close_price = self._to_decimal(
                self._extract_field(row, ["close", "close_price", "close_p", "adj_close", "adj._close"])
            )
            volume = self._to_int(
                self._extract_field(row, ["volume", "vol", "trading_volume"])
            )

            # Validation: at least close price must exist
            if close_price is None:
                logger.debug(f"Line {line_num}: Missing close price")
                return None

            # Validation: no negative prices
            for price, name in [
                (open_price, "open"),
                (high_price, "high"),
                (low_price, "low"),
                (close_price, "close"),
            ]:
                if price is not None and price < 0:
                    logger.debug(f"Line {line_num}: Negative {name} price: {price}")
                    return None

            return (
                trade_date,
                open_price,
                high_price,
                low_price,
                close_price,
                volume or 0,
                source_key,
            )

        except Exception as e:
            logger.debug(f"Line {line_num}: Parse error: {e}")
            return None

    @staticmethod
    def _extract_field(row: dict, candidates: list):
        """Try multiple column name candidates to find the value."""
        for name in candidates:
            if name in row and row[name] and row[name].strip():
                return row[name].strip()
        return None

    @staticmethod
    def _parse_date(value: str):
        """Try multiple date formats."""
        formats = [
            "%Y-%m-%d",
            "%m/%d/%Y",
            "%d-%m-%Y",
            "%d/%m/%Y",
            "%Y/%m/%d",
            "%Y-%m-%d %H:%M:%S",
            "%m/%d/%Y %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%b %d, %Y",      # e.g. "Apr 07, 2026"
        ]
        for fmt in formats:
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _to_decimal(value):
        """Convert string to float, return None on failure."""
        if value is None:
            return None
        try:
            # Remove commas from numbers like "1,234.56"
            cleaned = value.replace(",", "")
            return float(cleaned)
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def _to_int(value):
        """Convert string to int, return None on failure."""
        if value is None:
            return None
        try:
            cleaned = value.replace(",", "")
            return int(float(cleaned))
        except (ValueError, AttributeError):
            return None

    def load_multiple(self, files: List[dict]) -> List[dict]:
        """
        Load multiple files. Each entry: {"s3_key": ..., "local_path": ...}
        Returns list of stats dicts.
        """
        all_stats = []
        for f in files:
            stats = self.load_file(f["local_path"], f["s3_key"])
            all_stats.append(stats)
        return all_stats
