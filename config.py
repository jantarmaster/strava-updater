from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT_DIR / "strava_auto.sqlite3"

AUTO_TAG = "strava-auto-summary-v1"

SKIP_SPORT_TYPES = {
    "VirtualRide",
    "VirtualRun",
    "Workout",
    "IndoorRide",
}

SKIP_KEYWORDS = (
    "race",
    "závod",
    "zavod",
    "event",
    "marathon",
    "maraton",
    "test",
    "ftp",
)


@dataclass(frozen=True)
class Settings:
    strava_client_id: str
    strava_client_secret: str
    strava_refresh_token: str
    dry_run: bool = True
    per_page: int = 20
    db_path: Path = DEFAULT_DB_PATH


def _bool_from_env(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _int_from_env(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value)
    except ValueError:
        return default


def load_settings() -> Settings:
    load_dotenv()

    return Settings(
        strava_client_id=os.getenv("STRAVA_CLIENT_ID", "").strip(),
        strava_client_secret=os.getenv("STRAVA_CLIENT_SECRET", "").strip(),
        strava_refresh_token=os.getenv("STRAVA_REFRESH_TOKEN", "").strip(),
        dry_run=_bool_from_env(os.getenv("DRY_RUN"), default=True),
        per_page=_int_from_env(os.getenv("PER_PAGE"), default=20),
        db_path=Path(os.getenv("DB_PATH", str(DEFAULT_DB_PATH))).expanduser(),
    )
