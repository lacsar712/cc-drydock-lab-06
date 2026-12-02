"""进坞申请 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.ship_registry import get_ship


def list_applications(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        base = """
        SELECT a.*, s.ship_name, s.imo_code
        FROM dock_applications a
        JOIN ships s ON s.id = a.ship_id
        """
        if ship_id:
            return fetch_all(conn, base + " WHERE a.ship_id = ? ORDER BY a.id DESC", (ship_id,))
        return fetch_all(conn, base + " ORDER BY a.id DESC")


def create_application(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    ship = get_ship(int(payload["ship_id"]))
    if not ship:
        raise ValueError("船舶不存在")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        aid = execute(
            conn,
            """
            INSERT INTO dock_applications
            (ship_id, apply_no, planned_berth, planned_start, planned_end,
             priority, status, applicant, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["apply_no"],
                payload["planned_berth"],
                payload["planned_start"],
                payload["planned_end"],
                payload.get("priority", "普通"),
                payload.get("status", "待排坞"),
                actor,
                now,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "create", "dock_applications", aid, payload["apply_no"], now),
        )
    rows = list_applications()
    return next((r for r in rows if r["id"] == aid), {})


def advance_application(app_id: int, new_status: str, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        execute(
            conn,
            "UPDATE dock_applications SET status = ? WHERE id = ?",
            (new_status, app_id),
        )
        row = fetch_one(conn, "SELECT ship_id FROM dock_applications WHERE id = ?", (app_id,))
        if row and new_status == "进坞中":
            execute(
                conn,
                "UPDATE ships SET dock_status = '坞内检修' WHERE id = ?",
                (row["ship_id"],),
            )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "advance", "dock_applications", app_id, new_status, now),
        )
    with connect() as conn:
        return fetch_one(
            conn,
            """
            SELECT a.*, s.ship_name FROM dock_applications a
            JOIN ships s ON s.id = a.ship_id WHERE a.id = ?
            """,
            (app_id,),
        )