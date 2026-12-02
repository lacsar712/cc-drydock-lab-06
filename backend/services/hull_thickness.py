"""船体测厚 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one


def verdict_for(reading_mm: float, min_allow_mm: float) -> str:
    if reading_mm < min_allow_mm - 0.5:
        return "不合格"
    if reading_mm < min_allow_mm:
        return "临界"
    return "合格"


def list_readings(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT r.*, s.ship_name, s.imo_code
        FROM thickness_readings r
        JOIN ships s ON s.id = r.ship_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE r.ship_id = ? ORDER BY r.taken_at DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY r.taken_at DESC")


def record_reading(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    reading_mm = float(payload["reading_mm"])
    min_allow = float(payload["min_allow_mm"])
    verdict = verdict_for(reading_mm, min_allow)
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        rid = execute(
            conn,
            """
            INSERT INTO thickness_readings
            (ship_id, zone_code, plate_side, reading_mm, min_allow_mm, gauge_serial,
             taken_at, measured_by, verdict)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["zone_code"],
                payload["plate_side"],
                reading_mm,
                min_allow,
                payload.get("gauge_serial", ""),
                payload.get("taken_at", now),
                actor,
                verdict,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "reading", "thickness_readings", rid, verdict, now),
        )
    with connect() as conn:
        return fetch_one(
            conn,
            "SELECT * FROM thickness_readings WHERE id = ?",
            (rid,),
        ) or {}


def thickness_alert_board() -> list[dict[str, Any]]:
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT s.ship_name, r.zone_code, r.reading_mm, r.min_allow_mm, r.verdict
            FROM thickness_readings r
            JOIN ships s ON s.id = r.ship_id
            WHERE r.verdict != '合格'
            ORDER BY r.taken_at DESC
            """,
        )