"""缺陷分级 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services import dd06_gate

VALID_GRADES = {"A", "B", "C", "D"}


def list_defects(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT d.*, s.ship_name,
               r.zone_code AS linked_zone, r.verdict AS reading_verdict
        FROM defect_grades d
        JOIN ships s ON s.id = d.ship_id
        LEFT JOIN thickness_readings r ON r.id = d.linked_reading_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE d.ship_id = ? ORDER BY d.graded_at DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY d.graded_at DESC")


def grade_defect(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    grade = str(payload["grade"]).upper()
    if grade not in VALID_GRADES:
        raise ValueError("分级须在 A-D 内")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        did = execute(
            conn,
            """
            INSERT INTO defect_grades
            (ship_id, defect_code, location, grade, description, linked_reading_id, status, graded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["defect_code"],
                payload["location"],
                grade,
                payload["description"],
                payload.get("linked_reading_id"),
                payload.get("status", "待复核"),
                now,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "grade", "defect_grades", did, grade, now),
        )
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM defect_grades WHERE id = ?", (did,)) or {}


def confirm_defect(defect_id: int, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        execute(
            conn,
            "UPDATE defect_grades SET status = '已确认' WHERE id = ?",
            (defect_id,),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "confirm", "defect_grades", defect_id, "已确认", now),
        )
        return fetch_one(conn, "SELECT * FROM defect_grades WHERE id = ?", (defect_id,))


# ===================== drydock-06：缺陷分级降级写口 =====================

def downgrade_defect(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """缺陷分级「降级放行」写口。

    本函数是分级页唯一降级写入口，强制经过主能力
    「工单未闭环禁降级闸」：未闭环 -> dd06_gate.DowngradeBlocked，
    正式集合不落行，偷降影双写适航旁路账册。
    """
    return dd06_gate.downgrade_through_gate(payload, actor)


# 候选别名：分级联拒席/路由层可能按这些名字引用同一写口。
grade_downgrade = downgrade_defect
downgrade_release = downgrade_defect