from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from config import AUTO_TAG, SKIP_KEYWORDS, SKIP_SPORT_TYPES, Settings, load_settings


STRAVA_BASE_URL = "https://www.strava.com/api/v3"
STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DayPart:
    noun: str
    adjective: str


@dataclass(frozen=True)
class GeneratedSummary:
    new_name: str
    new_description: str
    day_part: str
    route_nature: str
    character: str
    sport: str
    distance_km: float
    elevation_m: float
    avg_speed_kmh: float
    commute: bool


def refresh_access_token(settings: Settings) -> tuple[str, str | None]:
    if not settings.strava_client_id or not settings.strava_client_secret or not settings.strava_refresh_token:
        raise ValueError(
            "Chybí Strava OAuth konfigurace. Vyplň STRAVA_CLIENT_ID, "
            "STRAVA_CLIENT_SECRET a STRAVA_REFRESH_TOKEN v .env."
        )

    response = requests.post(
        STRAVA_TOKEN_URL,
        data={
            "client_id": settings.strava_client_id,
            "client_secret": settings.strava_client_secret,
            "grant_type": "refresh_token",
            "refresh_token": settings.strava_refresh_token,
        },
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()

    access_token = payload["access_token"]
    new_refresh_token = payload.get("refresh_token")
    if new_refresh_token and new_refresh_token != settings.strava_refresh_token:
        logger.warning(
            "Strava vrátila nový refresh token. Aktualizuj STRAVA_REFRESH_TOKEN v .env."
        )

    return access_token, new_refresh_token


def strava_get(access_token: str, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | list[dict[str, Any]]:
    response = requests.get(
        f"{STRAVA_BASE_URL}{path}",
        headers={"Authorization": f"Bearer {access_token}"},
        params=params,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def strava_put(access_token: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = requests.put(
        f"{STRAVA_BASE_URL}{path}",
        headers={"Authorization": f"Bearer {access_token}"},
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def get_recent_activities(access_token: str, per_page: int = 20) -> list[dict[str, Any]]:
    payload = strava_get(access_token, "/athlete/activities", params={"page": 1, "per_page": per_page})
    if not isinstance(payload, list):
        raise TypeError("Neočekávaná odpověď ze Stravy pro /athlete/activities.")
    return payload


def get_activity_detail(access_token: str, activity_id: int) -> dict[str, Any]:
    payload = strava_get(access_token, f"/activities/{activity_id}")
    if not isinstance(payload, dict):
        raise TypeError(f"Neočekávaná odpověď ze Stravy pro aktivitu {activity_id}.")
    return payload


def get_day_part(start_date_local: str) -> DayPart:
    started_at = datetime.fromisoformat(start_date_local.replace("Z", "+00:00"))
    hour = started_at.hour

    if 5 <= hour < 8:
        return DayPart(noun="brzké ráno", adjective="brzký ranní")
    if 8 <= hour < 12:
        return DayPart(noun="dopoledne", adjective="dopolední")
    if 12 <= hour < 17:
        return DayPart(noun="odpoledne", adjective="odpolední")
    if 17 <= hour < 21:
        return DayPart(noun="večer", adjective="večerní")
    return DayPart(noun="noc", adjective="noční")


def sport_label(sport_type: str) -> str:
    labels = {
        "Ride": "kolo",
        "MountainBikeRide": "MTB",
        "GravelRide": "gravel",
        "EBikeRide": "e-bike",
        "EMountainBikeRide": "e-MTB",
        "Run": "běh",
        "TrailRun": "trail běh",
        "Walk": "chůze",
        "Hike": "výšlap",
    }
    return labels.get(sport_type, sport_type or "aktivita")


def route_nature(sport_type: str, distance_km: float, total_elevation_gain: float) -> str:
    elev_per_km = total_elevation_gain / distance_km if distance_km > 0 else 0.0

    if sport_type in {"MountainBikeRide", "EMountainBikeRide", "TrailRun"}:
        if elev_per_km >= 28:
            return "výrazně kopcovitá MTB/trail trasa"
        if elev_per_km >= 16:
            return "kopcovitá MTB/trail trasa"
        if elev_per_km >= 7:
            return "zvlněná lesní/trail trasa"
        return "rychlá lehká lesní/trail trasa"

    if sport_type in {"Ride", "EBikeRide", "GravelRide"}:
        if elev_per_km >= 22:
            return "kopcovitá cyklo trasa"
        if elev_per_km >= 10:
            return "zvlněná cyklo trasa"
        if elev_per_km >= 4:
            return "mírně zvlněná cyklo trasa"
        return "rovinatá rychlá cyklo trasa"

    if sport_type in {"Run", "TrailRun"}:
        if elev_per_km >= 25:
            return "kopcovitý běh"
        if elev_per_km >= 10:
            return "zvlněný běh"
        return "rovinatý běh"

    if sport_type == "Hike":
        if elev_per_km >= 40:
            return "prudší horský výšlap"
        if elev_per_km >= 20:
            return "kopcovitý výšlap"
        return "lehčí výšlap"

    return "běžná trasa"


def activity_character(distance_km: float, moving_time: int, total_elevation_gain: float) -> str:
    avg_speed_kmh = _avg_speed_kmh(distance_km, moving_time)

    if distance_km < 8:
        return "krátká aktivita"
    if distance_km < 25 and total_elevation_gain > 300:
        return "krátká intenzivní vyjížďka"
    if distance_km >= 50 and total_elevation_gain >= 800:
        return "delší kopcovitá vyjížďka"
    if distance_km >= 35 and avg_speed_kmh >= 25:
        return "rychlejší vytrvalostní jízda"
    if distance_km >= 25:
        return "středně dlouhá vyjížďka"
    return "běžná aktivita"


def commute_phrase(sport: str, started_at: str) -> str:
    started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
    if started.hour < 12:
        return f"{sport} – ranní komut do práce"
    return f"{sport} – večerní návrat domů"


def should_skip(activity: dict[str, Any], conn: sqlite3.Connection | None = None, dry_run: bool = True) -> tuple[bool, str]:
    activity_id = int(activity["id"])
    name = str(activity.get("name") or "")
    sport_type = str(activity.get("sport_type") or activity.get("type") or "")
    description = str(activity.get("description") or "")

    if conn is not None and was_processed(conn, activity_id, dry_run=dry_run):
        return True, "aktivita už je evidovaná v lokální SQLite databázi"

    if AUTO_TAG in description:
        return True, f"description už obsahuje marker {AUTO_TAG}"

    if sport_type in SKIP_SPORT_TYPES:
        return True, f"typ aktivity {sport_type} je ve skip seznamu"

    lowered_name = name.casefold()
    for keyword in SKIP_KEYWORDS:
        if keyword.casefold() in lowered_name:
            return True, f"název obsahuje skip keyword '{keyword}'"

    return False, ""


def build_summary(activity: dict[str, Any]) -> GeneratedSummary:
    sport_type = str(activity.get("sport_type") or activity.get("type") or "")
    sport = sport_label(sport_type)
    distance_km = float(activity.get("distance") or 0) / 1000
    elevation_m = float(activity.get("total_elevation_gain") or 0)
    moving_time = int(activity.get("moving_time") or 0)
    avg_speed = _avg_speed_kmh(distance_km, moving_time)
    started_at = str(activity.get("start_date_local") or activity.get("start_date") or "")
    day = get_day_part(started_at)
    nature = route_nature(sport_type, distance_km, elevation_m)
    character = activity_character(distance_km, moving_time, elevation_m)
    commute = bool(activity.get("commute"))
    original_description = str(activity.get("description") or "").strip()

    if commute:
        name_prefix = commute_phrase(sport, started_at)
    else:
        name_prefix = f"{sport} – {day.adjective} {nature}"

    new_name = f"{name_prefix} – {distance_km:.1f} km / {elevation_m:.0f} m+"
    block = "\n".join(
        [
            "---",
            "Automatický souhrn trasy",
            f"Denní doba: {day.noun}",
            f"Povaha trasy: {nature}",
            f"Charakter: {character}",
            f"Typ aktivity: {sport}",
            f"Vzdálenost: {distance_km:.1f} km",
            f"Nastoupáno: {elevation_m:.0f} m",
            f"Průměrná rychlost: {avg_speed:.1f} km/h",
            f"Dojíždění: {'ano' if commute else 'ne'}",
            f"Auto tag: {AUTO_TAG}",
        ]
    )
    new_description = f"{original_description}\n\n{block}" if original_description else block

    return GeneratedSummary(
        new_name=new_name,
        new_description=new_description,
        day_part=day.noun,
        route_nature=nature,
        character=character,
        sport=sport,
        distance_km=distance_km,
        elevation_m=elevation_m,
        avg_speed_kmh=avg_speed,
        commute=commute,
    )


def update_activity(access_token: str, activity_id: int, summary: GeneratedSummary, dry_run: bool) -> None:
    if dry_run:
        logger.info("DRY-RUN: update aktivity %s se neodesílá do Stravy.", activity_id)
        return

    strava_put(
        access_token,
        f"/activities/{activity_id}",
        payload={
            "name": summary.new_name,
            "description": summary.new_description,
        },
    )
    logger.info("Aktivita %s byla aktualizována ve Stravě.", activity_id)


def db(db_path: str | Path = "strava_auto.sqlite3") -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS processed_activities (
            activity_id INTEGER PRIMARY KEY,
            original_name TEXT NOT NULL,
            new_name TEXT NOT NULL,
            processed_at TEXT NOT NULL,
            dry_run INTEGER NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def was_processed(conn: sqlite3.Connection, activity_id: int, dry_run: bool = True) -> bool:
    if dry_run:
        cursor = conn.execute(
            "SELECT 1 FROM processed_activities WHERE activity_id = ? LIMIT 1",
            (activity_id,),
        )
    else:
        cursor = conn.execute(
            """
            SELECT 1
            FROM processed_activities
            WHERE activity_id = ? AND dry_run = 0
            LIMIT 1
            """,
            (activity_id,),
        )
    return cursor.fetchone() is not None


def mark_processed(
    conn: sqlite3.Connection,
    activity_id: int,
    original_name: str,
    new_name: str,
    dry_run: bool,
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO processed_activities (
            activity_id,
            original_name,
            new_name,
            processed_at,
            dry_run
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            activity_id,
            original_name,
            new_name,
            datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            1 if dry_run else 0,
        ),
    )
    conn.commit()


def main() -> None:
    settings = load_settings()
    logger.info("Startuji Strava auto summary. DRY_RUN=%s, PER_PAGE=%s", settings.dry_run, settings.per_page)

    access_token, _ = refresh_access_token(settings)
    activities = get_recent_activities(access_token, per_page=settings.per_page)
    logger.info("Načteno %s posledních aktivit.", len(activities))

    with closing(db(settings.db_path)) as conn:
        for activity in activities:
            activity_id = int(activity["id"])
            try:
                detail = get_activity_detail(access_token, activity_id)
                skip, reason = should_skip(detail, conn=conn, dry_run=settings.dry_run)
                if skip:
                    logger.info("Přeskakuji aktivitu %s: %s", activity_id, reason)
                    continue

                summary = build_summary(detail)
                original_name = str(detail.get("name") or "")

                logger.info("Aktivita %s", activity_id)
                logger.info("Starý název: %s", original_name)
                logger.info("Nový název:  %s", summary.new_name)

                update_activity(access_token, activity_id, summary, dry_run=settings.dry_run)
                mark_processed(conn, activity_id, original_name, summary.new_name, settings.dry_run)
            except requests.HTTPError as exc:
                logger.error("Strava API chyba u aktivity %s: %s", activity_id, exc)
            except Exception:
                logger.exception("Nepodařilo se zpracovat aktivitu %s, pokračuji další.", activity_id)


def _avg_speed_kmh(distance_km: float, moving_time: int) -> float:
    if moving_time <= 0:
        return 0.0
    return distance_km / (moving_time / 3600)


if __name__ == "__main__":
    main()
