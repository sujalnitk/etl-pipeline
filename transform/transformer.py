"""
SQL Transformer — Executes SQL transformation scripts in order.

Reads .sql files from the transform/sql/ directory and executes them
sequentially against MySQL. Each transformation is wrapped in
a transaction for atomicity.
"""

import logging
import time
from pathlib import Path
from typing import List

from mysql.connector import Error as MySQLError

from db.connection import DatabaseManager

logger = logging.getLogger(__name__)

SQL_DIR = Path(__file__).resolve().parent / "sql"


class Transformer:
    """Runs SQL-based transformations in order."""

    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def get_sql_files(self) -> List[Path]:
        """Return sorted list of .sql files in the sql/ directory."""
        if not SQL_DIR.exists():
            logger.error(f"SQL directory not found: {SQL_DIR}")
            return []

        files = sorted(SQL_DIR.glob("*.sql"))
        logger.info(f"Found {len(files)} SQL transformation file(s).")
        return files

    def run_all(self) -> dict:
        """
        Execute all SQL transformation files in order.
        Returns a summary dict.
        """
        summary = {
            "total_files": 0,
            "successful": 0,
            "failed": 0,
            "details": [],
        }

        sql_files = self.get_sql_files()
        summary["total_files"] = len(sql_files)

        for sql_file in sql_files:
            result = self._execute_sql_file(sql_file)
            summary["details"].append(result)
            if result["status"] == "success":
                summary["successful"] += 1
            else:
                summary["failed"] += 1

        logger.info(
            f"Transformations complete: "
            f"{summary['successful']}/{summary['total_files']} succeeded, "
            f"{summary['failed']} failed."
        )
        return summary

    def _execute_sql_file(self, sql_file: Path) -> dict:
        """Execute a single SQL file. Returns result dict."""
        result = {
            "file": sql_file.name,
            "status": "failed",
            "duration_seconds": 0,
            "rows_affected": 0,
            "error": None,
        }

        logger.info(f"Running transformation: {sql_file.name}")
        start = time.time()

        try:
            sql_content = sql_file.read_text()
            statements = self._split_statements(sql_content)

            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                total_affected = 0

                for stmt in statements:
                    try:
                        cursor.execute(stmt)
                        # Consume any result sets to prevent "Unread result found"
                        if cursor.with_rows:
                            cursor.fetchall()
                        total_affected += cursor.rowcount if cursor.rowcount > 0 else 0
                    except MySQLError as e:
                        logger.error(
                            f"Error in {sql_file.name}: {e}\n"
                            f"Statement: {stmt[:200]}..."
                        )
                        raise

                cursor.close()

            result["status"] = "success"
            result["rows_affected"] = total_affected

        except MySQLError as e:
            result["error"] = str(e)
            logger.error(f"Transformation failed: {sql_file.name} — {e}")
        except Exception as e:
            result["error"] = str(e)
            logger.error(f"Unexpected error in {sql_file.name}: {e}", exc_info=True)

        result["duration_seconds"] = round(time.time() - start, 2)
        logger.info(
            f"  → {result['status']} | {result['rows_affected']} rows | "
            f"{result['duration_seconds']}s"
        )
        return result

    @staticmethod
    def _split_statements(sql: str) -> list:
        """
        Split SQL text into individual statements.
        Handles multi-line comments and semicolons.
        """
        statements = []
        current = []

        for line in sql.splitlines():
            stripped = line.strip()

            # Skip empty lines and full-line comments
            if not stripped or stripped.startswith("--"):
                continue

            current.append(line)

            if stripped.endswith(";"):
                stmt = "\n".join(current).strip().rstrip(";").strip()
                if stmt:
                    statements.append(stmt)
                current = []

        # Handle last statement without trailing semicolon
        if current:
            stmt = "\n".join(current).strip().rstrip(";").strip()
            if stmt:
                statements.append(stmt)

        return statements
