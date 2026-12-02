"""适航放行证 service — draft/formal，正式签发作废草案."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one


def list_certificates(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT c.*, s.ship_name, s.imo_code
        FROM seaworth_certificates c
        JOIN ships s ON s.id = c.ship_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE c.ship_id = ? ORDER BY c.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY c.id DESC")


def create_draft(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        cid = execute(
            conn,
            """
            INSERT INTO seaworth_certificates
            (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["cert_no"],
                payload.get("cert_kind", "适航"),
                None,
                None,
                None,
                None,
                "草案",
                payload.get("remarks", ""),
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "draft", "seaworth_certificates", cid, payload["cert_no"], now),
        )
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (cid,)) or {}


def issue_formal_from_draft(draft_id: int, formal_cert_no: str, actor: str) -> dict[str, Any]:
    """正式签发作废同船草案：草案 status→作废，新正式证入账."""
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        draft = fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (draft_id,))
        if not draft or draft["status"] != "草案":
            raise ValueError("只能由草案转正")
        ship_id = int(draft["ship_id"])
        execute(
            conn,
            """
            UPDATE seaworth_certificates
            SET status = '作废', void_reason = '正式证签发替代'
            WHERE ship_id = ? AND status = '草案' AND id != ?
            """,
            (ship_id, draft_id),
        )
        execute(
            conn,
            "UPDATE seaworth_certificates SET status = '作废', void_reason = '已转正' WHERE id = ?",
            (draft_id,),
        )
        formal_id = execute(
            conn,
            """
            INSERT INTO seaworth_certificates
            (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ship_id,
                formal_cert_no,
                draft["cert_kind"],
                now,
                actor,
                None,
                draft_id,
                "正式",
                "由草案签发",
            ),
        )
        execute(
            conn,
            "UPDATE ships SET dock_status = '适航待证' WHERE id = ?",
            (ship_id,),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "issue_formal", "seaworth_certificates", formal_id, formal_cert_no, now),
        )
    with connect() as conn:
        row = fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (formal_id,))
        return row or {}