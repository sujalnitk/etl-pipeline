"""
Central configuration module.
Reads settings from .env file and validates required variables.
"""

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# ──────────────────────────────────────────────
# Resolve project root (parent of config/)
# ──────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH)


# ──────────────────────────────────────────────
# Typed configuration dataclass
# ──────────────────────────────────────────────
@dataclass(frozen=True)
class Settings:
    # AWS / S3
    aws_access_key_id: str
    aws_secret_access_key: str
    aws_region: str
    s3_bucket_name: str
    s3_prefix: str

    # MySQL
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str

    # Pipeline
    poll_interval_seconds: int
    download_dir: Path
    batch_size: int
    log_level: str


def _require(name: str) -> str:
    """Return env var or exit with a clear error."""
    value = os.getenv(name)
    if not value:
        print(f"[FATAL] Missing required environment variable: {name}")
        print(f"        Copy .env.example → .env and fill in your values.")
        sys.exit(1)
    return value


def load_settings() -> Settings:
    """Load and validate all settings from environment."""

    download_dir = PROJECT_ROOT / os.getenv("DOWNLOAD_DIR", "data/downloads")
    download_dir.mkdir(parents=True, exist_ok=True)

    # Ensure logs directory exists
    logs_dir = PROJECT_ROOT / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    return Settings(
        # AWS
        aws_access_key_id=_require("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=_require("AWS_SECRET_ACCESS_KEY"),
        aws_region=os.getenv("AWS_REGION", "us-east-1"),
        s3_bucket_name=_require("S3_BUCKET_NAME"),
        s3_prefix=os.getenv("S3_PREFIX", ""),

        # MySQL
        mysql_host=os.getenv("MYSQL_HOST", "localhost"),
        mysql_port=int(os.getenv("MYSQL_PORT", "3306")),
        mysql_user=_require("MYSQL_USER"),
        mysql_password=_require("MYSQL_PASSWORD"),
        mysql_database=_require("MYSQL_DATABASE"),

        # Pipeline
        poll_interval_seconds=int(os.getenv("POLL_INTERVAL_SECONDS", "60")),
        download_dir=download_dir,
        batch_size=int(os.getenv("BATCH_SIZE", "1000")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
