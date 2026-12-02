"""HTML page routes with left steel-blue rail navigation."""
from __future__ import annotations

import os
from pathlib import Path

from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.routing import Route

from auth import audit_actor, auth_context, login_user, logout_user, require_login, session_user

FRONTEND = Path(os.environ.get("DRYDOCK_FRONTEND", "/app/frontend"))
if not FRONTEND.is_dir():
    FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

NAV_ITEMS = [
    ("/ships", "船名册"),
    ("/dock-intake", "进坞申请"),
    ("/hull-thickness", "船体测厚"),
    ("/defect-grading", "缺陷分级"),
    ("/repair-orders", "修复工单"),
    ("/seaworth-cert", "适航放行证"),
    ("/detention-vault", "扣留匣"),
    ("/exit-survey", "出坞贯验"),
]

PAGE_FILES = {
    "/ships": "ships.html",
    "/dock-intake": "dock_intake.html",
    "/hull-thickness": "hull_thickness.html",
    "/defect-grading": "defect_grading.html",
    "/repair-orders": "repair_orders.html",
    "/seaworth-cert": "seaworth_cert.html",
    "/detention-vault": "detention_vault.html",
    "/exit-survey": "exit_survey.html",
}


def _static_file(name: str) -> Path:
    return FRONTEND / name


async def login_page(request: Request) -> Response:
    path = _static_file("login.html")
    if path.is_file():
        return FileResponse(path, media_type="text/html; charset=utf-8")
    return HTMLResponse("<p>登录页缺失</p>", status_code=500)


async def login_post(request: Request) -> Response:
    form = await request.form()
    username = str(form.get("username", "")).strip()
    password = str(form.get("password", ""))
    ok, _msg = login_user(request, username, password)
    if ok:
        return RedirectResponse("/ships", status_code=303)
    return RedirectResponse("/login?err=1", status_code=303)


async def logout_view(request: Request) -> Response:
    logout_user(request)
    return RedirectResponse("/login", status_code=303)


async def app_page(request: Request) -> Response:
    denied = require_login(request)
    if denied:
        return denied
    page_path = request.url.path
    filename = PAGE_FILES.get(page_path)
    if not filename:
        return HTMLResponse("未找到页面", status_code=404)
    path = _static_file(filename)
    if not path.is_file():
        return HTMLResponse("页面文件缺失", status_code=500)
    return FileResponse(path, media_type="text/html; charset=utf-8")


async def index_redirect(request: Request) -> Response:
    if session_user(request):
        return RedirectResponse("/ships", status_code=303)
    return RedirectResponse("/login", status_code=303)


async def static_asset(request: Request) -> Response:
    rel = request.path_params.get("path", "")
    safe = Path(rel)
    if ".." in safe.parts:
        return Response(status_code=403)
    target = FRONTEND / safe
    if not target.is_file():
        return Response(status_code=404)
    media = "text/css" if target.suffix == ".css" else "application/javascript"
    return FileResponse(target, media_type=media)


async def session_info(request: Request) -> HTMLResponse:
    denied = require_login(request)
    if denied:
        return HTMLResponse("redirect", status_code=401)
    ctx = auth_context(request)
    user_label = ctx["username"] or "未登录"
    role_label = "调度写库" if ctx["can_write"] else "观察只读"
    return HTMLResponse(f"当前：{user_label}（{role_label}）审计：{audit_actor(request)}")


page_routes = [
    Route("/", index_redirect, methods=["GET"]),
    Route("/login", login_page, methods=["GET"]),
    Route("/login", login_post, methods=["POST"]),
    Route("/logout", logout_view, methods=["GET", "POST"]),
    Route("/session-info", session_info, methods=["GET"]),
    Route("/static/{path:path}", static_asset, methods=["GET"]),
]
for route_path in PAGE_FILES:
    page_routes.append(Route(route_path, app_page, methods=["GET"]))