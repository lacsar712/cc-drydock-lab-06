"""JSON API for 坞检台 main chain."""
from __future__ import annotations

import json
from typing import Any, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from db import connect as db_connect
from auth import audit_actor, require_write
from services import dd06_gate
from services.defect_triage import confirm_defect, downgrade_defect, grade_defect, list_defects
from services.detention_box import list_vault_items, place_in_vault, release_vault_item
from services.dock_intake import advance_application, create_application, list_applications
from services.exit_survey import complete_survey, create_survey, list_surveys
from services.hull_thickness import list_readings, record_reading, thickness_alert_board
from services.repair_ticket import (
    close_work_order,
    closure_dependency_view,
    list_closure_dependencies,
    list_work_orders,
    open_work_order,
)
from services.seaworth_cert import (
    create_draft,
    issue_formal_from_draft,
    list_bypass_fingerprints,
    list_bypass_ledger,
    list_certificates,
    reconcile_shadow_06,
)
from services.ship_registry import create_ship, get_ship, list_ships, ship_summary, update_ship_status


async def _parse_json(request: Request) -> dict[str, Any]:
    try:
        body = await request.body()
        if not body:
            return {}
        return json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


async def _write_guard(request: Request) -> JSONResponse | None:
    return require_write(request)


async def ships_list(request: Request) -> JSONResponse:
    status = request.query_params.get("status")
    return JSONResponse({"items": list_ships(status)})


async def ships_detail(request: Request) -> JSONResponse:
    ship_id = int(request.path_params["ship_id"])
    row = get_ship(ship_id)
    if not row:
        return JSONResponse({"error": "未找到"}, status_code=404)
    return JSONResponse(row)


async def ships_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = create_ship(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def ships_status(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    ship_id = int(request.path_params["ship_id"])
    payload = await _parse_json(request)
    row = update_ship_status(ship_id, payload.get("dock_status", ""), audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def dock_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_applications(sid)})


async def dock_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    try:
        row = create_application(payload, audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def dock_advance(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    app_id = int(request.path_params["app_id"])
    payload = await _parse_json(request)
    row = advance_application(app_id, payload.get("status", ""), audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def thickness_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_readings(sid), "alerts": thickness_alert_board()})


async def thickness_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = record_reading(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def defects_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_defects(sid)})


async def defects_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    try:
        row = grade_defect(payload, audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def defects_confirm(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    defect_id = int(request.path_params["defect_id"])
    row = confirm_defect(defect_id, audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def workorders_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_work_orders(sid)})


async def workorders_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = open_work_order(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def workorders_close(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    wo_id = int(request.path_params["wo_id"])
    row = close_work_order(wo_id, audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def certs_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_certificates(sid)})


async def certs_draft(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = create_draft(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def certs_issue(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    draft_id = int(request.path_params["draft_id"])
    payload = await _parse_json(request)
    try:
        row = issue_formal_from_draft(draft_id, payload.get("cert_no", ""), audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row})


async def vault_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_vault_items(sid)})


async def vault_place(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = place_in_vault(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def vault_release(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    vault_id = int(request.path_params["vault_id"])
    row = release_vault_item(vault_id, audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def survey_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_surveys(sid)})


async def survey_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = create_survey(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def survey_complete(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    survey_id = int(request.path_params["survey_id"])
    try:
        row = complete_survey(survey_id, audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row})


async def dashboard(request: Request) -> JSONResponse:
    board = dd06_gate.build_board()
    return JSONResponse(
        {
            "ship_status_breakdown": ship_summary(),
            "thickness_alerts": thickness_alert_board(),
            # drydock-06：总览改读旁路降级指纹集 + 两套互斥集合对账
            "dd06": {
                "signature": dd06_gate.BONE_SIGNATURE,
                "gate_name": dd06_gate.GATE_NAME,
                "fixture_key": dd06_gate.FIXTURE_KEY,
                "race_key": dd06_gate.RACE_KEY,
                "formal_set_name": dd06_gate.FORMAL_SET_NAME,
                "shadow_set_name": dd06_gate.SHADOW_SET_NAME,
                "formal_count": len(board["formal_set"]),
                "shadow_fingerprint_count": len(board["shadow_set"]),
                "shadow_set": board["shadow_set"],
                "reconcile": board["reconcile"],
            },
        }
    )


# ===================== drydock-06：工单未闭环禁降级闸 =====================

async def dd06_board(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse(dd06_gate.build_board(sid))


async def dd06_gate_cards(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_closure_dependencies(sid), "signature": dd06_gate.BONE_SIGNATURE})


async def dd06_closure_light(request: Request) -> JSONResponse:
    wo_id = request.query_params.get("wo_id")
    wo_no = request.query_params.get("wo_no")
    if not wo_id and not wo_no:
        return JSONResponse({"error": "须提供 wo_id 或 wo_no"}, status_code=400)
    card = closure_dependency_view(int(wo_id)) if wo_id else dd06_gate.get_closure_card(wo_no=wo_no)
    return JSONResponse({"item": card, "signature": dd06_gate.BONE_SIGNATURE})


async def dd06_formal_set(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse(
        {
            "set_name": dd06_gate.FORMAL_SET_NAME,
            "items": dd06_gate.list_formal_downgrades(sid),
            "signature": dd06_gate.BONE_SIGNATURE,
        }
    )


async def dd06_shadow_set(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse(
        {
            "set_name": dd06_gate.SHADOW_SET_NAME,
            "items": list_bypass_fingerprints(sid, trusted_only=True),
            "ledger": list_bypass_ledger(sid),
            "signature": dd06_gate.BONE_SIGNATURE,
        }
    )


async def dd06_reconcile(request: Request) -> JSONResponse:
    recon = reconcile_shadow_06(audit_actor(request))
    return JSONResponse({"item": recon, "signature": dd06_gate.BONE_SIGNATURE})


async def dd06_snapshot_refresh(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    wo_id = payload.get("wo_id")
    if not wo_id:
        return JSONResponse({"error": "须提供 wo_id"}, status_code=400)
    with db_connect() as conn:
        snap = dd06_gate.sync_snapshot_from_wo(conn, int(wo_id))
    if not snap:
        return JSONResponse({"error": "工单不存在"}, status_code=404)
    return JSONResponse({"ok": True, "item": snap})


async def dd06_downgrade(request: Request) -> JSONResponse:
    """降级写口：工单未闭环禁降级闸（主能力 HTTP 写口）。"""
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    actor = audit_actor(request)
    try:
        result = downgrade_defect(payload, actor)
    except dd06_gate.DowngradeBlocked as exc:
        return JSONResponse(
            {
                "ok": False,
                "error": str(exc),
                "code": exc.code,
                "gate_key": exc.gate_key,
                "edge": "shadow-blocked",
                "closure": exc.closure,
                "shadow": exc.shadow,
                "signature": dd06_gate.BONE_SIGNATURE,
            },
            status_code=exc.status_code,
        )
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    return JSONResponse(
        {
            "ok": True,
            "edge": result["edge"],
            "item": result["formal"],
            "closure": result["closure"],
            "signature": dd06_gate.BONE_SIGNATURE,
        },
        status_code=201,
    )


async def defects_downgrade_alias(request: Request) -> JSONResponse:
    """分级页别名写口：POST /api/defects/{defect_id}/downgrade。"""
    denied = await _write_guard(request)
    if denied:
        return denied
    defect_id = int(request.path_params["defect_id"])
    payload = await _parse_json(request)
    payload.setdefault("defect_id", defect_id)
    return await dd06_downgrade(request)


api_routes = [
    Route("/api/dashboard", dashboard, methods=["GET"]),
    Route("/api/ships", ships_list, methods=["GET"]),
    Route("/api/ships", ships_create, methods=["POST"]),
    Route("/api/ships/{ship_id:int}", ships_detail, methods=["GET"]),
    Route("/api/ships/{ship_id:int}/status", ships_status, methods=["POST"]),
    Route("/api/dock-applications", dock_list, methods=["GET"]),
    Route("/api/dock-applications", dock_create, methods=["POST"]),
    Route("/api/dock-applications/{app_id:int}/advance", dock_advance, methods=["POST"]),
    Route("/api/thickness", thickness_list, methods=["GET"]),
    Route("/api/thickness", thickness_create, methods=["POST"]),
    Route("/api/defects", defects_list, methods=["GET"]),
    Route("/api/defects", defects_create, methods=["POST"]),
    Route("/api/defects/{defect_id:int}/confirm", defects_confirm, methods=["POST"]),
    Route("/api/work-orders", workorders_list, methods=["GET"]),
    Route("/api/work-orders", workorders_create, methods=["POST"]),
    Route("/api/work-orders/{wo_id:int}/close", workorders_close, methods=["POST"]),
    # ===== drydock-06：工单未闭环禁降级闸 =====
    Route("/api/dd06/board", dd06_board, methods=["GET"]),
    Route("/api/dd06/gate-cards", dd06_gate_cards, methods=["GET"]),
    Route("/api/dd06/closure-light", dd06_closure_light, methods=["GET"]),
    Route("/api/dd06/formal-set", dd06_formal_set, methods=["GET"]),
    Route("/api/dd06/shadow-set", dd06_shadow_set, methods=["GET"]),
    Route("/api/dd06/reconcile", dd06_reconcile, methods=["GET"]),
    Route("/api/dd06/snapshot/refresh", dd06_snapshot_refresh, methods=["POST"]),
    Route("/api/dd06/downgrade", dd06_downgrade, methods=["POST"]),
    Route("/api/defects/{defect_id:int}/downgrade", defects_downgrade_alias, methods=["POST"]),
    Route("/api/certificates", certs_list, methods=["GET"]),
    Route("/api/certificates/draft", certs_draft, methods=["POST"]),
    Route("/api/certificates/draft/{draft_id:int}/issue", certs_issue, methods=["POST"]),
    Route("/api/vault", vault_list, methods=["GET"]),
    Route("/api/vault", vault_place, methods=["POST"]),
    Route("/api/vault/{vault_id:int}/release", vault_release, methods=["POST"]),
    Route("/api/surveys", survey_list, methods=["GET"]),
    Route("/api/surveys", survey_create, methods=["POST"]),
    Route("/api/surveys/{survey_id:int}/complete", survey_complete, methods=["POST"]),
]