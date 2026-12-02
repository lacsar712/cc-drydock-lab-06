"""修复工单 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.defect_triage import list_defects
from services import dd06_gate


def list_work_orders(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT w.*, s.ship_name, d.defect_code, d.grade
        FROM repair_work_orders w
        JOIN ships s ON s.id = w.ship_id
        LEFT JOIN defect_grades d ON d.id = w.defect_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE w.ship_id = ? ORDER BY w.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY w.id DESC")


def open_work_order(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        wid = execute(
            conn,
            """
            INSERT INTO repair_work_orders
            (ship_id, wo_no, defect_id, trade, scope_text, status, dispatcher, started_at, closed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["wo_no"],
                payload.get("defect_id"),
                payload["trade"],
                payload["scope_text"],
                payload.get("status", "待派发"),
                actor,
                payload.get("started_at"),
                None,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "open", "repair_work_orders", wid, payload["wo_no"], now),
        )
    rows = list_work_orders()
    return next((r for r in rows if r["id"] == wid), {})


def close_work_order(wo_id: int, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        # IMMEDIATE 写锁：与「降级写口」的闸事务串行化，
        # 关单与降级同窗竞争时不会出现双成互盖。
        conn.execute("BEGIN IMMEDIATE")
        wo = fetch_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (wo_id,))
        if not wo:
            return None
        execute(
            conn,
            """
            UPDATE repair_work_orders
            SET status = '已关闭', closed_at = ?
            WHERE id = ?
            """,
            (now, wo_id),
        )
        # 闭环依赖闸键交坞检快照表：关单同事务回刷为已闭环/绿灯。
        dd06_gate.sync_snapshot_from_wo(conn, wo_id, now)
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "close", "repair_work_orders", wo_id, "已关闭（drydock-06 闭环依赖回刷快照）", now),
        )
        return fetch_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (wo_id,))


def closure_dependency_view(wo_id: int) -> dict[str, Any]:
    """工单闭环依赖读口（闭环灯栏数据源）。

    与降级写口严格分区：本函数只读 ``repair_work_orders`` 闭环依赖字段
    （status/closed_at）与坞检快照，不产生任何降级写。
    灯态 green/red/grey 三值，灰灯（依赖缺失）不算过关。
    """
    card = dd06_gate.get_closure_card(wo_id=int(wo_id))
    with connect() as conn:
        wo = fetch_one(
            conn,
            "SELECT id, wo_no, ship_id, defect_id, status, dispatcher, started_at, closed_at "
            "FROM repair_work_orders WHERE id = ?",
            (int(wo_id),),
        )
    view = {"work_order": wo}
    view.update(card)
    return view


def list_closure_dependencies(ship_id: int | None = None) -> list[dict[str, Any]]:
    """全部工单的闭环依赖灯卡（两页 06 卡片共用）。"""
    return dd06_gate.list_gate_cards(ship_id)


def pending_defects_for_wo() -> list[dict[str, Any]]:
    confirmed = [d for d in list_defects() if d.get("status") == "已确认"]
    return confirmed