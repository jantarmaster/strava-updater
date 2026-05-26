from __future__ import annotations

import sqlite3

from strava_auto import (
    AUTO_TAG,
    activity_character,
    build_summary,
    get_day_part,
    mark_processed,
    route_nature,
    should_skip,
    was_processed,
)


def test_day_part_boundaries() -> None:
    assert get_day_part("2026-05-26T05:00:00").noun == "brzké ráno"
    assert get_day_part("2026-05-26T08:00:00").noun == "dopoledne"
    assert get_day_part("2026-05-26T12:00:00").noun == "odpoledne"
    assert get_day_part("2026-05-26T17:00:00").noun == "večer"
    assert get_day_part("2026-05-26T21:00:00").noun == "noc"


def test_route_nature_for_mtb() -> None:
    assert route_nature("MountainBikeRide", 18.4, 420) == "kopcovitá MTB/trail trasa"
    assert route_nature("MountainBikeRide", 10, 290) == "výrazně kopcovitá MTB/trail trasa"


def test_activity_character() -> None:
    assert activity_character(7.9, 2000, 20) == "krátká aktivita"
    assert activity_character(18.4, 3600, 420) == "krátká intenzivní vyjížďka"
    assert activity_character(60, 10800, 900) == "delší kopcovitá vyjížďka"


def test_build_summary_commute() -> None:
    summary = build_summary(
        {
            "id": 1,
            "name": "Morning Ride",
            "sport_type": "MountainBikeRide",
            "distance": 18400,
            "total_elevation_gain": 420,
            "moving_time": 3540,
            "start_date_local": "2026-05-26T07:30:00",
            "commute": True,
            "description": "Původní poznámka",
        }
    )

    assert summary.new_name == "MTB – ranní komut do práce – 18.4 km / 420 m+"
    assert "Původní poznámka" in summary.new_description
    assert f"Auto tag: {AUTO_TAG}" in summary.new_description


def test_should_skip_marker_and_keyword() -> None:
    skip, reason = should_skip({"id": 1, "name": "Ride", "sport_type": "Ride", "description": AUTO_TAG})
    assert skip
    assert "marker" in reason

    skip, reason = should_skip({"id": 2, "name": "FTP test", "sport_type": "Ride", "description": ""})
    assert skip
    assert "skip keyword" in reason


def test_was_processed_dry_run_does_not_block_real_run() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE processed_activities (
            activity_id INTEGER PRIMARY KEY,
            original_name TEXT NOT NULL,
            new_name TEXT NOT NULL,
            processed_at TEXT NOT NULL,
            dry_run INTEGER NOT NULL
        )
        """
    )

    mark_processed(conn, 123, "old", "new", dry_run=True)

    assert was_processed(conn, 123, dry_run=True)
    assert not was_processed(conn, 123, dry_run=False)
