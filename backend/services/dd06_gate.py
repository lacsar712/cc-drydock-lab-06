"""drydock-06 主能力：工单未闭环禁降级闸。

工程形态（任务卡钉死）：
- 主能力「工单未闭环禁降级闸」= 降级写口 + 未完旁影分岔；
- 远航十八闭环依赖闸键（``DD06-CLOSURE-DEP:<wo_no>``）交坞检快照表
  ``dd06_closure_snapshots``，每次决策在同一写事务内回刷 live 工单；
  未闭环则拒正式写、拒回刷计数 +1，并把偷降影交适航旁路账册
  ``dd06_bypass_ledger`` + 指纹轨 ``dd06_bypass_fingerprints`` 同事务双写；
- 现行正式读口改读「可降级正式集合」``dd06_formal_downgrades``；
  总览改读「旁路降级指纹集」（trusted）；两套结果集互斥；
- 灯与钮分栏：本模块只产出闭环灯态（green/red/grey），写口独立；
  灰灯（依赖缺失）fail-closed，绝不算过关。

骨签：drydock-06-工单未闭环禁降级闸
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services import seaworth_cert

BONE_SIGNATURE = "drydock-06-工单未闭环禁降级闸"
GATE_NAME = "工单未闭环禁降级闸"
FIXTURE_KEY = "工单未闭环却降级放行"
FIXTURE_KEY_FULL = "drydock-06:fixture:工单未闭环却降级放行"
RACE_KEY = "race_dd_close_grade_06"
RECON_KEY = "影子对账-06"
FORMAL_SET_NAME = "可降级正式集合"
SHADOW_SET_NAME = "旁路降级指纹集"

CODE_WO_NOT_CLOSED = "WO_NOT_CLOSED"
CODE_CLOSURE_DEP_MISSING = "CLOSURE_DEP_MISSING"

LIGHT_GREEN = "green"
LIGHT_RED = "red"
LIGHT_GREY = "grey"
LIGHT_LABELS = {
    LIGHT_GREEN: "闭环已闭·绿灯",
    LIGHT_RED: "工单未闭环·红灯",
    LIGHT_GREY: "闭环依赖缺失·灰灯（不算过关）",
}

VALID_TO_GRADES = {"A", "B", "C", "D"}


class DowngradeBlocked(Exception):
    """闸口拦截：未闭环/依赖缺失时降级正式写口不得成立。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        gate_key: str | None = None,
        closure: dict[str, Any] | None = None,
        shadow: dict[str, Any] | None = None,
        status_code: int = 409,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.gate_key = gate_key
        self.closure = closure
        self.shadow = shadow
        self.status_code = status_code


def dd06_now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def gate_key_for_wo_no(wo_no: str) -> str:
    """闭环依赖闸键：工单闭环依赖字段与降级写口分区的隔离键。"""
    return f"DD06-CLOSURE-DEP:{wo_no}"


def classify_light(*, dependency_exists: bool, is_closed: bool | None) -> str:
    """灯态只由闭环依赖字段决定；灰灯永远不等于放行。"""
    if not dependency_exists or is_closed is None:
        return LIGHT_GREY
    return LIGHT_GREEN if is_closed else LIGHT_RED


def _find_wo(conn, wo_id: Any = None, wo_no: Any = None) -> dict[str, Any] | None:
    if wo_id not in (None, ""):
        return fetch_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (int(wo_id),))
    if wo_no:
        return fetch_one(conn, "SELECT * FROM repair_work_orders WHERE wo_no = ?", (str(wo_no),))
    return None


def _card_from_wo(conn, wo: dict[str, Any]) -> dict[str, Any]:
    """把一张工单翻译成闭环依赖卡（只读侧，与降级写口分区）。"""
    gate_key = gate_key_for_wo_no(wo["wo_no"])
    is_closed = wo.get("status") == "已关闭" and bool(wo.get("closed_at"))
    defect_code = wo.get("defect_code")
    defect_grade = wo.get("grade")
    if wo.get("defect_id"):
        defect = fetch_one(conn, "SELECT defect_code, grade FROM defect_grades WHERE id = ?", (wo["defect_id"],))
        if defect:
            defect_code = defect.get("defect_code") or defect_code
            defect_grade = defect.get("grade") or defect_grade
    snap = fetch_one(conn, "SELECT * FROM dd06_closure_snapshots WHERE gate_key = ?", (gate_key,))
    light = classify_light(dependency_exists=True, is_closed=bool(is_closed))
    return {
        "gate_key": gate_key,
        "wo_id": wo["id"],
        "wo_no": wo["wo_no"],
        "ship_id": wo["ship_id"],
        "defect_id": wo.get("defect_id"),
        "defect_code": defect_code,
        "defect_grade": defect_grade,
        "closure_field": "closed_at",
        "closure_field_desc": "闭环依赖字段：repair_work_orders.status='已关闭' 且 closed_at 非空",
        "wo_status": wo.get("status"),
        "closed_at": wo.get("closed_at"),
        "is_closed": bool(is_closed),
        "dependency_exists": True,
        "light": light,
        "light_label": LIGHT_LABELS[light],
        "snapshot": snap,
    }


def get_closure_card(*, wo_id: Any = None, wo_no: Any = None) -> dict[str, Any]:
    """闭环灯读口：灯与钮分栏中的「灯栏」数据源。"""
    with connect() as conn:
        wo = _find_wo(conn, wo_id, wo_no)
        if wo is None:
            return {
                "gate_key": None,
                "wo_id": int(wo_id) if wo_id not in (None, "") else None,
                "wo_no": wo_no,
                "ship_id": None,
                "defect_id": None,
                "defect_code": None,
                "defect_grade": None,
                "closure_field": "closed_at",
                "closure_field_desc": "闭环依赖字段缺失：查无此工单",
                "wo_status": None,
                "closed_at": None,
                "is_closed": None,
                "dependency_exists": False,
                "light": LIGHT_GREY,
                "light_label": LIGHT_LABELS[LIGHT_GREY],
                "snapshot": None,
            }
        return _card_from_wo(conn, wo)


def upsert_closure_snapshot(conn, card: dict[str, Any], now: str, *, reject: bool = False) -> dict[str, Any]:
    """闸键交坞检快照表：回刷闭环态；拒入时累计 reject_refresh_count（拒回刷）。"""
    state = "已闭环" if card.get("is_closed") else "未闭环"
    existing = fetch_one(conn, "SELECT id FROM dd06_closure_snapshots WHERE gate_key = ?", (card["gate_key"],))
    if existing:
        execute(
            conn,
            """
            UPDATE dd06_closure_snapshots SET
                ship_id = ?, wo_id = ?, wo_no = ?, defect_id = ?,
                closure_field = 'closed_at', closure_state = ?, is_closed = ?, light = ?,
                snapshot_source = 'dock-inspection-snapshot', snapshot_at = ?,
                refresh_count = refresh_count + 1,
                reject_refresh_count = reject_refresh_count + ?,
                updated_at = ?
            WHERE gate_key = ?
            """,
            (
                card.get("ship_id"),
                card.get("wo_id"),
                card.get("wo_no"),
                card.get("defect_id"),
                state,
                1 if card.get("is_closed") else 0,
                card.get("light", LIGHT_GREY),
                now,
                1 if reject else 0,
                now,
                card["gate_key"],
            ),
        )
    else:
        execute(
            conn,
            """
            INSERT INTO dd06_closure_snapshots
            (gate_key, ship_id, wo_id, wo_no, defect_id, closure_field, closure_state,
             is_closed, light, snapshot_source, snapshot_at, refresh_count,
             reject_refresh_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'closed_at', ?, ?, ?, 'dock-inspection-snapshot', ?,
                    1, ?, ?, ?)
            """,
            (
                card["gate_key"],
                card.get("ship_id"),
                card.get("wo_id"),
                card.get("wo_no"),
                card.get("defect_id"),
                state,
                1 if card.get("is_closed") else 0,
                card.get("light", LIGHT_GREY),
                now,
                1 if reject else 0,
                now,
                now,
            ),
        )
    return fetch_one(conn, "SELECT * FROM dd06_closure_snapshots WHERE gate_key = ?", (card["gate_key"],)) or {}


def sync_snapshot_from_wo(conn, wo_id: int, now: str | None = None) -> dict[str, Any] | None:
    """关单事务内同连接回刷快照（关单与闸口读到同一线性化状态）。"""
    now = now or dd06_now()
    wo = fetch_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (int(wo_id),))
    if not wo:
        return None
    card = _card_from_wo(conn, wo)
    return upsert_closure_snapshot(conn, card, now, reject=False)


def list_formal_downgrades(ship_id: int | None = None) -> list[dict[str, Any]]:
    """可降级正式集合（现行正式读口）。"""
    with connect() as conn:
        sql = "SELECT * FROM dd06_formal_downgrades"
        if ship_id:
            return fetch_all(conn, sql + " WHERE ship_id = ? ORDER BY id DESC", (int(ship_id),))
        return fetch_all(conn, sql + " ORDER BY id DESC")


def list_shadow_fingerprints(ship_id: int | None = None) -> list[dict[str, Any]]:
    """旁路降级指纹集（总览改读；默认剔除假绿/可放行污染行）。"""
    return seaworth_cert.list_bypass_fingerprints(ship_id, trusted_only=True)


def list_gate_cards(ship_id: int | None = None) -> list[dict[str, Any]]:
    """两页卡片数据源：每张工单一张闭环灯卡 + 所选边状态。"""
    with connect() as conn:
        sql = """
            SELECT w.*, s.ship_name, s.imo_code, d.defect_code AS defect_code,
                   d.grade AS defect_grade
            FROM repair_work_orders w
            JOIN ships s ON s.id = w.ship_id
            LEFT JOIN defect_grades d ON d.id = w.defect_id
        """
        params: tuple = ()
        if ship_id:
            sql += " WHERE w.ship_id = ?"
            params = (int(ship_id),)
        rows = fetch_all(conn, sql + " ORDER BY w.id DESC", params)
        cards: list[dict[str, Any]] = []
        for wo in rows:
            card = _card_from_wo(conn, wo)
            card["ship_name"] = wo.get("ship_name")
            card["imo_code"] = wo.get("imo_code")
            formal = fetch_one(
                conn,
                "SELECT * FROM dd06_formal_downgrades WHERE gate_key = ? ORDER BY id DESC LIMIT 1",
                (card["gate_key"],),
            )
            shadow_row = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM dd06_bypass_fingerprints WHERE gate_key = ?",
                (card["gate_key"],),
            )
            shadow_count = int((shadow_row or {}).get("n") or 0)
            card["formal"] = formal
            card["shadow_count"] = shadow_count
            card["edge_state"] = "formal" if formal else ("shadow-blocked" if shadow_count else "clean")
            cards.append(card)
        # 远航十八 06 夹具卡钉在最前，保证两页卡片可见
        cards.sort(key=lambda c: 0 if c.get("wo_no") == "WO-YH18-DD06" else 1)
        return cards


def build_board(ship_id: int | None = None) -> dict[str, Any]:
    """一次取齐：灯卡 + 两套互斥读集合 + 账册 + 对账。"""
    return {
        "signature": BONE_SIGNATURE,
        "gate_name": GATE_NAME,
        "fixture_key": FIXTURE_KEY,
        "fixture_key_full": FIXTURE_KEY_FULL,
        "race_key": RACE_KEY,
        "recon_key": RECON_KEY,
        "formal_set_name": FORMAL_SET_NAME,
        "shadow_set_name": SHADOW_SET_NAME,
        "cards": list_gate_cards(ship_id),
        "formal_set": list_formal_downgrades(ship_id),
        "shadow_set": list_shadow_fingerprints(ship_id),
        "bypass_ledger": seaworth_cert.list_bypass_ledger(ship_id),
        "reconcile": seaworth_cert.reconcile_shadow_06(),
    }


def downgrade_through_gate(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """降级写口（主能力）。

    同事务 ``BEGIN IMMEDIATE`` 串行化关单/降级同窗竞争：
    - 闭环满足 -> 写「可降级正式集合」，返回 edge=formal；
    - 闭环未满足 -> 不写正式；坞检快照拒回刷计数 +1；
      适航旁路账册 + 指纹轨同事务双写，抛 DowngradeBlocked（带 shadow）；
    - 依赖缺失（灰灯）-> fail-closed，同样拒绝。
    """
    now = dd06_now()
    ship_id = payload.get("ship_id")
    wo_id = payload.get("wo_id")
    wo_no = payload.get("wo_no")
    defect_id = payload.get("defect_id")
    from_grade = str(payload.get("from_grade") or "").strip().upper()
    to_grade = str(payload.get("to_grade") or "").strip().upper()
    if not from_grade or to_grade not in VALID_TO_GRADES:
        raise ValueError("降级分级须提供原分级且目标分级在 A-D 内")
    downgrade_no = str(payload.get("downgrade_no") or f"DG-DD06-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}")
    attempt_ref = str(payload.get("attempt_ref") or f"ATT-{uuid.uuid4().hex[:12]}")

    outcome: dict[str, Any] = {}
    with connect() as conn:
        # 写锁先行：与 close_work_order 的 IMMEDIATE 事务互斥，消除同窗双成。
        conn.execute("BEGIN IMMEDIATE")
        wo = _find_wo(conn, wo_id, wo_no)
        if wo is None and defect_id:
            wo = fetch_one(
                conn,
                "SELECT * FROM repair_work_orders WHERE defect_id = ? ORDER BY id DESC LIMIT 1",
                (int(defect_id),),
            )

        if wo is None:
            gate_key = f"DD06-CLOSURE-DEP:MISSING-{defect_id or wo_id or wo_no or uuid.uuid4().hex[:8]}"
            card = {
                "gate_key": gate_key,
                "wo_id": int(wo_id) if wo_id not in (None, "") else None,
                "wo_no": wo_no,
                "ship_id": int(ship_id) if ship_id else 0,
                "defect_id": int(defect_id) if defect_id else None,
                "defect_code": None,
                "closure_field": "closed_at",
                "wo_status": None,
                "closed_at": None,
                "is_closed": False,
                "dependency_exists": False,
                "light": LIGHT_GREY,
                "light_label": LIGHT_LABELS[LIGHT_GREY],
            }
            fingerprint = "FP-SHADOW-" + hashlib.sha1(
                f"{gate_key}|{attempt_ref}|{now}".encode("utf-8")
            ).hexdigest()[:12]
            tracks = seaworth_cert.insert_bypass_tracks(
                conn,
                gate_key=gate_key,
                ship_id=int(ship_id) if ship_id else 0,
                attempt_ref=attempt_ref,
                fingerprint=fingerprint,
                from_grade=from_grade,
                to_grade=to_grade,
                actor=actor,
                defect_id=int(defect_id) if defect_id else None,
                detail="闭环依赖缺失（灰灯）：fail-closed 拒绝降级正式写",
                now=now,
            )
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                (actor, "dd06_downgrade_blocked", "dd06_gate", None,
                 f"{CODE_CLOSURE_DEP_MISSING} {gate_key} {from_grade}>{to_grade} fp={fingerprint}", now),
            )
            outcome = {"blocked": True, "code": CODE_CLOSURE_DEP_MISSING, "card": card,
                        "shadow": {"fingerprint": fingerprint, "attempt_ref": attempt_ref, **tracks}}
        else:
            card = _card_from_wo(conn, wo)
            if ship_id:
                card["ship_id"] = int(ship_id)
            upsert_closure_snapshot(conn, card, now, reject=not card["is_closed"])

            if not card["is_closed"]:
                fingerprint = "FP-SHADOW-" + hashlib.sha1(
                    f"{card['gate_key']}|{attempt_ref}|{now}".encode("utf-8")
                ).hexdigest()[:12]
                tracks = seaworth_cert.insert_bypass_tracks(
                    conn,
                    gate_key=card["gate_key"],
                    ship_id=int(card.get("ship_id") or wo["ship_id"]),
                    attempt_ref=attempt_ref,
                    fingerprint=fingerprint,
                    from_grade=from_grade,
                    to_grade=to_grade,
                    actor=actor,
                    defect_id=card.get("defect_id"),
                    wo_id=card.get("wo_id"),
                    wo_no=card.get("wo_no"),
                    defect_code=card.get("defect_code"),
                    detail=f"工单未闭环（status={card['wo_status']}, closed_at={card['closed_at']}）：禁降级闸拦截，双写旁路账册",
                    now=now,
                )
                execute(
                    conn,
                    "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                    (actor, "dd06_downgrade_blocked", "dd06_gate", int(wo["id"]),
                     f"{CODE_WO_NOT_CLOSED} {card['gate_key']} {from_grade}>{to_grade} fp={fingerprint}", now),
                )
                outcome = {"blocked": True, "code": CODE_WO_NOT_CLOSED, "card": card,
                           "shadow": {"fingerprint": fingerprint, "attempt_ref": attempt_ref, **tracks}}
            else:
                fingerprint = "FP-FORMAL-" + hashlib.sha1(
                    f"{card['gate_key']}|{downgrade_no}|{now}".encode("utf-8")
                ).hexdigest()[:12]
                formal_id = execute(
                    conn,
                    """
                    INSERT INTO dd06_formal_downgrades
                    (gate_key, downgrade_no, fingerprint, ship_id, defect_id, wo_id, wo_no,
                     defect_code, from_grade, to_grade, transition, release_set, edge,
                     closure_state, closed_evidence, status, actor, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'formal', '已闭环', ?,
                            '正式降级', ?, ?)
                    """,
                    (
                        card["gate_key"],
                        downgrade_no,
                        fingerprint,
                        int(card.get("ship_id") or wo["ship_id"]),
                        card.get("defect_id"),
                        card.get("wo_id"),
                        card.get("wo_no"),
                        card.get("defect_code"),
                        from_grade,
                        to_grade,
                        f"{from_grade}>{to_grade}",
                        FORMAL_SET_NAME,
                        f"work_order {card['wo_no']} status=已关闭 closed_at={card['closed_at']}",
                        actor,
                        now,
                    ),
                )
                execute(
                    conn,
                    "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                    (actor, "dd06_downgrade_formal", "dd06_formal_downgrades", formal_id,
                     f"{card['gate_key']} {from_grade}>{to_grade} no={downgrade_no} fp={fingerprint}", now),
                )
                formal = fetch_one(conn, "SELECT * FROM dd06_formal_downgrades WHERE id = ?", (formal_id,))
                outcome = {"blocked": False, "code": None, "card": card, "formal": formal}

    if outcome["blocked"]:
        raise DowngradeBlocked(
            outcome["code"],
            f"工单未闭环禁降级闸拦截：{outcome['card'].get('wo_no')} 闭环依赖未满足"
            f"（{outcome['card'].get('light_label')}），降级正式写口已拒，影入适航旁路账册。",
            gate_key=outcome["card"].get("gate_key"),
            closure=outcome["card"],
            shadow=outcome["shadow"],
        )
    return {"edge": "formal", "formal": outcome["formal"], "closure": outcome["card"]}
