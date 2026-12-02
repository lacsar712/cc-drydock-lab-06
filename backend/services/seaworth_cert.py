"""适航放行证 service — draft/formal，正式签发作废草案。

drydock-06 追加：适航旁路账册（未闭环偷降影）双写两轨与影子对账-06。
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one

DD06_RECON_KEY = "影子对账-06"
DD06_SIGNATURE = "drydock-06-工单未闭环禁降级闸"
DD06_SHADOW_SET_NAME = "旁路降级指纹集"


def _dd06_now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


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


# ===================== drydock-06：适航旁路账册 / 影子对账 =====================

def insert_bypass_tracks(
    conn,
    *,
    gate_key: str,
    ship_id: int,
    attempt_ref: str,
    fingerprint: str,
    from_grade: str,
    to_grade: str,
    actor: str,
    defect_id: int | None = None,
    wo_id: int | None = None,
    wo_no: str | None = None,
    defect_code: str | None = None,
    detail: str | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    """同事务双写两轨：旁路账册行 + 旁路降级指纹行。

    必须由闸口在同一个 ``conn`` 事务内调用 —— 账册与指纹要么同时成立，
    要么一起回滚，杜绝单轨丢失导致的联查假绿。
    """
    now = now or _dd06_now()
    transition = f"{from_grade}>{to_grade}"
    ledger_no = f"BL-DD06-{attempt_ref}"[:64]
    ledger_id = execute(
        conn,
        """
        INSERT INTO dd06_bypass_ledger
        (ledger_no, attempt_ref, gate_key, ship_id, defect_id, wo_id, wo_no,
         defect_code, from_grade, to_grade, transition, track, verdict,
         releasable, actor, detail, created_at, reconciled)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '适航旁路账册',
                '拦截-工单未闭环', 0, ?, ?, ?, 0)
        """,
        (
            ledger_no,
            attempt_ref,
            gate_key,
            int(ship_id),
            defect_id,
            wo_id,
            wo_no,
            defect_code,
            str(from_grade),
            str(to_grade),
            transition,
            actor,
            detail or "工单未闭环禁降级闸：正式写口拒绝，转入适航旁路账册",
            now,
        ),
    )
    fingerprint_id = execute(
        conn,
        """
        INSERT INTO dd06_bypass_fingerprints
        (fingerprint, attempt_ref, gate_key, ledger_id, ship_id, defect_code,
         wo_no, grade_transition, set_name, is_fake_green, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            fingerprint,
            attempt_ref,
            gate_key,
            ledger_id,
            int(ship_id),
            defect_code,
            wo_no,
            transition,
            DD06_SHADOW_SET_NAME,
            now,
        ),
    )
    return {
        "ledger_id": ledger_id,
        "fingerprint_id": fingerprint_id,
        "ledger_no": ledger_no,
        "fingerprint": fingerprint,
        "attempt_ref": attempt_ref,
        "gate_key": gate_key,
    }


def list_bypass_ledger(ship_id: int | None = None) -> list[dict[str, Any]]:
    """适航旁路账册轨全量读口（含被故障污染的假绿行，供对账亮红）。"""
    with connect() as conn:
        sql = "SELECT * FROM dd06_bypass_ledger"
        if ship_id:
            return fetch_all(conn, sql + " WHERE ship_id = ? ORDER BY id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY id DESC")


def list_bypass_fingerprints(ship_id: int | None = None, *, trusted_only: bool = True) -> list[dict[str, Any]]:
    """旁路降级指纹集读口。

    ``trusted_only=True``（总览改读默认）剔除任何被标假绿/可放行的影：
    未闭环影永远不得混进可放行读集合。
    """
    with connect() as conn:
        sql = (
            "SELECT f.*, l.releasable AS releasable, l.verdict AS ledger_verdict, "
            "l.ledger_no AS ledger_no, l.actor AS actor "
            "FROM dd06_bypass_fingerprints f "
            "LEFT JOIN dd06_bypass_ledger l ON l.id = f.ledger_id"
        )
        params: tuple = ()
        where = []
        if ship_id:
            where.append("f.ship_id = ?")
            params = (ship_id,)
        if trusted_only:
            where.append("COALESCE(f.is_fake_green, 0) = 0")
            where.append("COALESCE(l.releasable, 0) = 0")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY f.id DESC"
        return fetch_all(conn, sql, params)


def reconcile_shadow_06(actor: str = "system") -> dict[str, Any]:
    """影子对账-06：联查可降级正式集合与旁路降级指纹集。

    互斥判据（全部满足才 ok=True / 「互斥一致」）：
    - 正式指纹与旁路指纹无交集；
    - 没有任何未闭环影被标 releasable / is_fake_green（假绿计数为 0）；
    - 可放行闸键（正式闸键 ∩ 假绿闸键）交集为空；
    - 账册轨与指纹轨一一配对（同事务双写完整性）。
    任一不满足 -> ok=False / 「假绿异常」，并落对账运行留痕。
    """
    now = _dd06_now()
    with connect() as conn:
        formal = fetch_all(conn, "SELECT * FROM dd06_formal_downgrades")
        ledger = fetch_all(conn, "SELECT * FROM dd06_bypass_ledger")
        fingerprints = fetch_all(
            conn,
            "SELECT f.*, l.releasable AS ledger_releasable "
            "FROM dd06_bypass_fingerprints f "
            "LEFT JOIN dd06_bypass_ledger l ON l.id = f.ledger_id",
        )

        formal_fps = {r["fingerprint"] for r in formal if r.get("fingerprint")}
        shadow_fps = {r["fingerprint"] for r in fingerprints if r.get("fingerprint")}
        overlap_fingerprints = sorted(formal_fps & shadow_fps)

        fake_green_keys: set[str] = set()
        for row in ledger:
            if int(row.get("releasable") or 0) != 0:
                fake_green_keys.add(row["gate_key"])
        for row in fingerprints:
            if int(row.get("is_fake_green") or 0) != 0 or int(row.get("ledger_releasable") or 0) != 0:
                fake_green_keys.add(row["gate_key"])

        formal_keys = {r["gate_key"] for r in formal if r.get("gate_key")}
        releasable_overlap_keys = sorted(formal_keys & fake_green_keys)

        ledger_ids = {int(r["id"]) for r in ledger}
        fp_ledger_ids = {int(r["ledger_id"]) for r in fingerprints}
        orphan_fingerprints = [int(r["id"]) for r in fingerprints if int(r["ledger_id"]) not in ledger_ids]
        ledger_without_fingerprint = sorted(ledger_ids - fp_ledger_ids)
        track_pair_missing = len(orphan_fingerprints) + len(ledger_without_fingerprint)

        ok = (
            not overlap_fingerprints
            and not fake_green_keys
            and not releasable_overlap_keys
            and track_pair_missing == 0
        )
        result = "互斥一致" if ok else "假绿异常"
        detail = {
            "formal_count": len(formal),
            "ledger_count": len(ledger),
            "fingerprint_count": len(fingerprints),
            "overlap_fingerprints": overlap_fingerprints,
            "fake_green_keys": sorted(fake_green_keys),
            "releasable_overlap_keys": releasable_overlap_keys,
            "orphan_fingerprints": orphan_fingerprints,
            "ledger_without_fingerprint": ledger_without_fingerprint,
            "actor": actor,
        }
        run_id = execute(
            conn,
            """
            INSERT INTO dd06_reconcile_runs
            (run_key, signature, ok, result, formal_count, shadow_count,
             fake_green_count, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                DD06_RECON_KEY,
                DD06_SIGNATURE,
                1 if ok else 0,
                result,
                len(formal),
                len(fingerprints),
                len(fake_green_keys),
                json.dumps(detail, ensure_ascii=False),
                now,
            ),
        )

    return {
        "run_id": run_id,
        "run_key": DD06_RECON_KEY,
        "signature": DD06_SIGNATURE,
        "ok": ok,
        "result": result,
        "formal_count": len(formal),
        "shadow_count": len(fingerprints),
        "fake_green_count": len(fake_green_keys),
        "fake_green_keys": sorted(fake_green_keys),
        "overlap_fingerprints": overlap_fingerprints,
        "releasable_overlap_keys": releasable_overlap_keys,
        "track_pair_missing": track_pair_missing,
        "detail": detail,
        "created_at": now,
    }