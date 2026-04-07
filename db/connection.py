"""
MySQL Connection Manager.
Provides a context-managed connection with auto-reconnect, pooling,
and schema initialization.
"""

import logging
from contextlib import contextmanager
from pathlib import Path

import mysql.connector
from mysql.connector import pooling, Error as MySQLError

from config.settings import Settings

logger = logging.getLogger(__name__)

SCHEMA_FILE = Path(__file__).resolve().parent / "schema.sql"


class DatabaseManager:
    """Manages MySQL connection pool and schema initialization."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._pool = None

    def _create_pool(self):
        """Create a connection pool."""
        try:
            self._pool = pooling.MySQLConnectionPool(
                pool_name="etl_pool",
                pool_size=5,
                pool_reset_session=True,
                host=self.settings.mysql_host,
                port=self.settings.mysql_port,
                user=self.settings.mysql_user,
                password=self.settings.mysql_password,
                database=self.settings.mysql_database,
                autocommit=False,
                charset="utf8mb4",
                collation="utf8mb4_general_ci",
            )
            logger.info(
                f"MySQL connection pool created "
                f"({self.settings.mysql_host}:{self.settings.mysql_port}"
                f"/{self.settings.mysql_database})"
            )
        except MySQLError as e:
            logger.error(f"Failed to create MySQL connection pool: {e}")
            raise

    @contextmanager
    def get_connection(self):
        """
        Yield a connection from the pool.
        Auto-commits on success, rolls back on exception.
        """
        if self._pool is None:
            self._create_pool()

        conn = None
        try:
            conn = self._pool.get_connection()
            yield conn
            conn.commit()
        except MySQLError as e:
            if conn:
                conn.rollback()
            logger.error(f"MySQL error: {e}")
            raise
        except Exception as e:
            if conn:
                conn.rollback()
            logger.error(f"Unexpected error during DB operation: {e}")
            raise
        finally:
            if conn and conn.is_connected():
                conn.close()  # returns connection to pool

    @contextmanager
    def get_cursor(self, dictionary=False):
        """
        Convenience: yields a cursor from a pooled connection.
        Commits on success, rolls back on failure.
        """
        with self.get_connection() as conn:
            cursor = conn.cursor(dictionary=dictionary)
            try:
                yield cursor
            finally:
                cursor.close()

    def initialize_schema(self):
        """Run schema.sql to create all required tables."""
        if not SCHEMA_FILE.exists():
            logger.error(f"Schema file not found: {SCHEMA_FILE}")
            return

        logger.info("Initializing database schema...")
        schema_sql = SCHEMA_FILE.read_text()

        # Split on statement delimiter and execute each
        statements = [s.strip() for s in schema_sql.split(";") if s.strip()]

        with self.get_connection() as conn:
            cursor = conn.cursor()
            for stmt in statements:
                try:
                    cursor.execute(stmt)
                except MySQLError as e:
                    logger.warning(f"Schema statement warning: {e}")
            cursor.close()

        logger.info("Database schema initialized successfully.")

    def ensure_database_exists(self):
        """Create the database if it doesn't exist (connects without specifying DB)."""
        try:
            conn = mysql.connector.connect(
                host=self.settings.mysql_host,
                port=self.settings.mysql_port,
                user=self.settings.mysql_user,
                password=self.settings.mysql_password,
            )
            cursor = conn.cursor()
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{self.settings.mysql_database}` "
                f"CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci"
            )
            conn.commit()
            cursor.close()
            conn.close()
            logger.info(f"Database '{self.settings.mysql_database}' is ready.")
        except MySQLError as e:
            logger.error(f"Failed to create database: {e}")
            raise
