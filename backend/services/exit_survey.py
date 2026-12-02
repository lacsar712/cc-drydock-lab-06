"""出坞贯验 service."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.hull_thickness import list_readings
from services.repair_ticket import list_work_orders
from services.seaworth_cert import list_certificates


def list_surveys(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT e.*, s.ship_name, s.imo_code
        FROM exit_surveys e
        JOIN ships s ON s.id = e.ship_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE e.ship_id = ? ORDER BY e.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY e.id DESC")


def build_checklist(ship_id: int) -> dict[str, bool]:
    readings = list_readings(ship_id)
    thickness_ok = all(r.get("verdict") != "不合格" for r in readings)
    open_wo = [w for w in list_work_orders(ship_id) if w.get("status") != "已关闭"]
    hull_ok = len(open_wo) == 0
    certs = list_certificates(ship_id)
    cert_ready = any(c.get("status") == "正式" for c in certs)
    return {
        "hull_repair": hull_ok,
        "thickness_ok": thickness_ok,
        "cert_ready": cert_ready,
    }


def create_survey(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    ship_id = int(payload["ship_id"])
    checklist = build_checklist(ship_id)
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        sid = execute(
            conn,
            """
            INSERT INTO exit_surveys
            (ship_id, survey_no, checklist_json, result, surveyed_by, surveyed_at, gate_clearance)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ship_id,
                payload["survey_no"],
                json.dumps(checklist, ensure_ascii=False),
                "待贯验",
                None,
                None,
                "未放行",
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "create", "exit_surveys", sid, payload["survey_no"], now),
        )
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (sid,)) or {}


def complete_survey(survey_id: int, actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        row = fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (survey_id,))
        if not row:
            raise ValueError("贯验单不存在")
        checklist = json.loads(row["checklist_json"])
        all_ok = all(checklist.values())
        result = "通过" if all_ok else "不通过"
        gate = "已放行" if all_ok else "未放行"
        execute(
            conn,
            """
            UPDATE exit_surveys
            SET result = ?, surveyed_by = ?, surveyed_at = ?, gate_clearance = ?
            WHERE id = ?
            """,
            (result, actor, now, gate, survey_id),
        )
        if all_ok:
            execute(
                conn,
                "UPDATE ships SET dock_status = '已出坞' WHERE id = ?",
                (row["ship_id"],),
            )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "complete", "exit_surveys", survey_id, result, now),
        )
    with connect() as conn:
        updated = fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (survey_id,))
        return updated or {}