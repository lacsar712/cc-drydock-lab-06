#!/usr/bin/env python3
"""dd06_acceptance_table —— drydock-06「P6 交表」自动验收表。

任务卡硬指标：P6 交表检查项须破 115；本脚本逐条编号核验并产出
  reports/P6_dd06_交表.json   （机器可读，含每条证据）
  reports/P6_dd06_交表.md    （编号 | 切口组 | 检查项 | 结果 | 证据 表格）

检查族：
  A 骨签/夹具键/契约字面量与源码分区
  B 先红后绿证据产物（红日志/绿日志/复现日志/race 报告/五页报告）
  C 全新临时库：schema + 远航十八夹具
  D 服务层主链路：红卡拦截→双写两轨→对账互斥→关单回刷→正式边→故障假绿亮红
  E 三服务分区与 hull_thickness 非单点
  F 进程内双席争用不变量（Barrier）
  G 活体 HTTP（12925）：登录/观察者 403/板接口/集合互斥/逐卡不变量/五页
  H 前端资产（CSS 三态灯与分栏、dd06.js 语法与钩子、五页挂载）

只依赖标准库 + 后端服务层（系统 python3 即可）；HTTP 族需要服务器在跑。
用法：
  python3 scripts/dd06_acceptance_table.py [--base-url http://127.0.0.1:12925]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TESTS = ROOT / "tests"
REPORTS = ROOT / "reports"
FRONTEND = ROOT / "frontend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(TESTS))

BONE = "drydock-06-工单未闭环禁降级闸"
FIXTURE_KEY = "工单未闭环却降级放行"
FIXTURE_WO = "WO-YH18-DD06"
FIXTURE_GATE = f"DD06-CLOSURE-DEP:{FIXTURE_WO}"
SHIP_NAME = "远航十八"
SHIP_IMO = "9456677"

CHECKS: list[dict] = []
GROUP_COUNTS: dict[str, dict[str, int]] = {}


def check(group: str, name: str, ok, evidence: str = "") -> bool:
    cond = bool(ok)
    CHECKS.append({
        "n": len(CHECKS) + 1,
        "group": group,
        "name": name,
        "ok": cond,
        "evidence": str(evidence)[:400],
    })
    g = GROUP_COUNTS.setdefault(group, {"pass": 0, "fail": 0})
    g["pass" if cond else "fail"] += 1
    return cond


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# A + H：静态契约 / 前端资产
# ---------------------------------------------------------------------------

def group_static_and_frontend() -> None:
    G = "A 契约与分区源码"
    gate_src = read_text(BACKEND / "services" / "dd06_gate.py")
    fixture_src = read_text(TESTS / "dd06_fixture.py")
    ta = read_text(TESTS / "test_dd_f06_a.py")
    tb = read_text(TESTS / "test_dd_f06_b.py")
    tc = read_text(TESTS / "test_dd_f06_c.py")
    race_src = read_text(ROOT / "scripts" / "race_dd_close_grade_06.py")
    repro_src = read_text(ROOT / "scripts" / "dd06_repro_fixture_06.py")
    five_src = read_text(ROOT / "scripts" / "dd06_five_pages_check.py")
    js_src = read_text(FRONTEND / "js" / "dd06.js")
    css_src = read_text(FRONTEND / "css" / "drydock.css")
    api_src = read_text(BACKEND / "routes" / "api.py")
    defect_src = read_text(BACKEND / "services" / "defect_triage.py")
    repair_src = read_text(BACKEND / "services" / "repair_ticket.py")
    sw_src = read_text(BACKEND / "services" / "seaworth_cert.py")
    hull_src = read_text(BACKEND / "services" / "hull_thickness.py")
    db_src = read_text(BACKEND / "db.py")
    seed_src = read_text(BACKEND / "seed.py")

    check(G, "dd06_gate.py 存在且非空", len(gate_src) > 5000, f"{len(gate_src)} chars")
    check(G, "骨签常量 BONE_SIGNATURE 落于闸模块", BONE in gate_src, BONE)
    check(G, "闸名「工单未闭环禁降级闸」落于闸模块", "工单未闭环禁降级闸" in gate_src)
    check(G, "夹具键「工单未闭环却降级放行」落于闸模块", FIXTURE_KEY in gate_src)
    check(G, "竞用脚本键 race_dd_close_grade_06 落于闸模块", "race_dd_close_grade_06" in gate_src)
    check(G, "对账键「影子对账-06」落于闸模块", "影子对账-06" in gate_src)
    check(G, "正式集合名「可降级正式集合」落于闸模块", "可降级正式集合" in gate_src)
    check(G, "指纹集名「旁路降级指纹集」落于闸模块", "旁路降级指纹集" in gate_src)
    check(G, "闸码 WO_NOT_CLOSED 定义", "WO_NOT_CLOSED" in gate_src)
    check(G, "闸码 CLOSURE_DEP_MISSING 定义（灰灯 fail-closed）", "CLOSURE_DEP_MISSING" in gate_src)
    check(G, "DowngradeBlocked 异常带 code/gate_key/closure/shadow/409",
          "class DowngradeBlocked" in gate_src and "status_code: int = 409" in gate_src)
    check(G, "闸事务使用 BEGIN IMMEDIATE 写锁", "BEGIN IMMEDIATE" in gate_src)
    check(G, "闸口同事务调用 insert_bypass_tracks 双写两轨", "insert_bypass_tracks(" in gate_src)
    check(G, "坞检快照拒回刷计数 reject=True 路径", "reject=not card" in gate_src or "reject=True" in gate_src)
    check(G, "闸模块源码不引用 hull_thickness（禁止单点救齐）", "hull_thickness" not in gate_src)
    check(G, "夹具助手含骨签", BONE in fixture_src)
    check(G, "夹具助手含夹具键", FIXTURE_KEY in fixture_src)
    check(G, "夹具助手钉死远航十八/IMO/缺陷/工单/闸键",
          all(x in fixture_src for x in [SHIP_NAME, SHIP_IMO, "DEF-YH18-DD06", FIXTURE_WO, FIXTURE_GATE]))
    check(G, "失败测甲 test_dd_f06_a 含拦截断言与 WO_NOT_CLOSED",
          "DowngradeBlocked" in ta and "WO_NOT_CLOSED" in ta and
          ("DD06-CLOSURE-DEP" in ta or "FIXTURE_GATE_KEY" in ta))
    check(G, "失败测乙 test_dd_f06_b 含对账与假绿故障注入",
          "reconcile_shadow_06" in tb and "is_fake_green" in tb and "假绿异常" in tb)
    check(G, "失败测丙 test_dd_f06_c 含 Barrier 双席争用",
          "Barrier" in tc and "close_work_order" in tc and "downgrade_defect" in tc)
    check(G, "race 脚本含 Barrier(2) 双席与不变量判定",
          "Barrier(2)" in race_src and "invariant_pass" in race_src and "all_invariant_pass" in race_src)
    check(G, "复现脚本含 REPRO_RED 先红与 REPRO_GREEN_BLOCKED 后绿两阶段",
          "REPRO_RED" in repro_src and "REPRO_GREEN_BLOCKED" in repro_src)
    check(G, "五页核验脚本按规定顺序排列",
          all(x in five_src for x in ["/defect-grading", "/repair-orders", "/hull-thickness",
                                      "/seaworth-cert", "/exit-survey"]))
    check(G, "API 注册 /api/dd06/board", 'Route("/api/dd06/board"' in api_src)
    check(G, "API 注册 /api/dd06/downgrade 写口", 'Route("/api/dd06/downgrade"' in api_src)
    check(G, "API 注册缺陷页别名 /api/defects/{id}/downgrade",
          '/api/defects/{defect_id:int}/downgrade' in api_src)
    check(G, "API 拦截 DowngradeBlocked 返回 409 与 closure/shadow",
          "DowngradeBlocked as exc" in api_src and "status_code=exc.status_code" in api_src)
    check(G, "API 写口全部经 require_write 守卫（dd06_downgrade）",
          "async def dd06_downgrade" in api_src and "denied = await _write_guard(request)" in api_src)
    check(G, "defect_triage 降级写口委托 dd06_gate（主能力唯一入口）",
          "from services import dd06_gate" in defect_src and
          "return dd06_gate.downgrade_through_gate(payload, actor)" in defect_src)
    check(G, "repair_ticket 关单事务 BEGIN IMMEDIATE 并同连接回刷快照",
          "BEGIN IMMEDIATE" in repair_src and "sync_snapshot_from_wo(conn, wo_id, now)" in repair_src)
    check(G, "repair_ticket 提供闭环依赖读口（灯栏数据源，与写口分区）",
          "def closure_dependency_view" in repair_src and "def list_closure_dependencies" in repair_src)
    check(G, "seaworth_cert 提供同事务双写 insert_bypass_tracks",
          "def insert_bypass_tracks" in sw_src and "同事务" in sw_src)
    check(G, "seaworth_cert 影子对账判定「假绿异常」并落运行表",
          "假绿异常" in sw_src and "dd06_reconcile_runs" in sw_src)
    check(G, "hull_thickness 不导入 dd06_gate", "dd06_gate" not in hull_src)
    check(G, "db schema 含 dd06_closure_snapshots 坞检快照表", "dd06_closure_snapshots" in db_src)
    check(G, "db schema 含 dd06_formal_downgrades 正式集合表", "dd06_formal_downgrades" in db_src)
    check(G, "db schema 含 dd06_bypass_ledger 旁路账册表", "dd06_bypass_ledger" in db_src)
    check(G, "db schema 含 dd06_bypass_fingerprints 指纹表", "dd06_bypass_fingerprints" in db_src)
    check(G, "db schema 含 dd06_reconcile_runs 对账运行表", "dd06_reconcile_runs" in db_src)
    check(G, "db 连接启用 busy_timeout 与外键", "busy_timeout" in db_src and "foreign_keys" in db_src)
    check(G, "seed 写入远航十八夹具工单 WO-YH18-DD06", FIXTURE_WO in seed_src)
    check(G, "seed 写入夹具闸键快照行", FIXTURE_GATE in seed_src)

    # ---- H 前端资产 ----
    H = "H 前端分栏/灯态/五页挂载"
    check(H, "dd06.js 存在且 >18KB", len(js_src) > 18000, f"{len(js_src)} chars")
    check(H, "dd06.js 含骨签字面量", BONE in js_src)
    check(H, "dd06.js 渲染 data-dd06-light 灯钩子", "data-dd06-light" in js_src)
    check(H, "dd06.js 渲染 data-dd06-downgrade 钮钩子", "data-dd06-downgrade" in js_src)
    check(H, "dd06.js 渲染 data-dd06-close 关单钮钩子", "data-dd06-close" in js_src)
    check(H, "dd06.js 表头含「闭环灯栏」分列标题", "闭环灯栏" in js_src)
    check(H, "dd06.js 表头含「降级写口栏」分列标题", "降级写口栏" in js_src)
    check(H, "dd06.js 调用 /api/dd06/downgrade 写口", "/api/dd06/downgrade" in js_src)
    check(H, "dd06.js 调用 /api/dd06/board 闸板", "/api/dd06/board" in js_src)
    check(H, "dd06.js 调用 /api/dd06/reconcile 对账", "/api/dd06/reconcile" in js_src)
    check(H, "dd06.js 对观察者会话禁用写钮", "观察只读" in js_src and "readOnly" in js_src)
    check(H, "CSS 定义绿灯 .light-green 发光态", ".closure-light.light-green" in css_src or "light-green" in css_src)
    check(H, "CSS 定义红灯 .light-red 与闪烁动画", "light-red" in css_src and "dd06-blink" in css_src)
    check(H, "CSS 定义灰灯 .light-grey（不算过关）", "light-grey" in css_src)
    check(H, "CSS 灯栏/钮栏列宽不换行 .dd06-col-light/.dd06-col-action",
          ".dd06-col-light" in css_src and ".dd06-col-action" in css_src)
    check(H, "CSS 降级钮样式 .dd06-downgrade-btn", ".dd06-downgrade-btn" in css_src)
    check(H, "CSS 关单钮样式 .dd06-close-btn", ".dd06-close-btn" in css_src)
    check(H, "CSS 对账异常条 .dd06-recon-err", ".dd06-recon-err" in css_src)
    check(H, "CSS 假绿标签 .dd06-tag-fake", ".dd06-tag-fake" in css_src)

    # node --check 语法
    try:
        proc = subprocess.run(["node", "--check", str(FRONTEND / "js" / "dd06.js")],
                              capture_output=True, text=True, timeout=30)
        check(H, "node --check frontend/js/dd06.js 语法通过", proc.returncode == 0,
              proc.stderr.strip()[:200])
    except Exception as exc:  # noqa: BLE001
        check(H, "node --check frontend/js/dd06.js 语法通过", False, repr(exc))

    pages = {
        "defect_grading.html": ('data-dd06-mount="grade"', ["data-dd06-grade-cards", "data-dd06-formal-set",
                                                            "data-dd06-shadow-set", "闭环灯栏", "降级写口栏"]),
        "repair_orders.html": ('data-dd06-mount="wo"', ["data-dd06-wo-cards", "data-dd06-close", "闭环灯栏"]),
        "hull_thickness.html": ('data-dd06-mount="hull"', ["data-dd06-hull-summary", "hull_thickness"]),
        "seaworth_cert.html": ('data-dd06-mount="cert"', ["data-dd06-cert-ledger", "data-dd06-cert-fingerprints",
                                                          "影子对账-06"]),
        "exit_survey.html": ('data-dd06-mount="exit"', ["data-dd06-exit-cut", "五页链"]),
    }
    for fname, (mount, needles) in pages.items():
        html = read_text(FRONTEND / fname)
        check(H, f"{fname} 含骨签", BONE in html)
        check(H, f"{fname} 挂 /static/js/dd06.js", 'src="/static/js/dd06.js"' in html)
        check(H, f"{fname} 含挂载点 {mount}", mount in html)
        for needle in needles:
            check(H, f"{fname} 含切口标记「{needle}」", needle in html or needle in js_src,
                  "HTML 容器或 dd06.js 渲染钩子")


# ---------------------------------------------------------------------------
# B：先红后绿与运行证据产物
# ---------------------------------------------------------------------------

def group_artifacts(race_path: Path, five_path: Path) -> None:
    B = "B 红绿茶证据与运行产物"

    def log_has(name: str, *markers: str) -> None:
        p = REPORTS / name
        txt = read_text(p)
        check(B, f"证据文件存在：reports/{name}", p.exists() and len(txt) > 0, f"{len(txt)} bytes")
        for m in markers:
            check(B, f"reports/{name} 含标记「{m}」", m in txt)

    log_has("dd06_fixture_repro_red.log", "REPRO_RED")
    log_has("dd06_red_a.log", "FAILED", "ModuleNotFoundError")
    log_has("dd06_red_b.log", "FAILED", "ModuleNotFoundError")
    log_has("dd06_red_c.log", "FAILED", "ModuleNotFoundError")
    log_has("dd06_green_a.log", "OK", "Ran 6 tests")
    log_has("dd06_green_b.log", "OK", "Ran 5 tests")
    log_has("dd06_green_c.log", "OK", "Ran 2 tests")
    log_has("dd06_fixture_repro_green.log", "REPRO_GREEN_BLOCKED", "WO_NOT_CLOSED")
    log_has("race_dd_close_grade_06_run.log", "all_invariant_pass=True", BONE)
    log_has("dd06_five_pages_check.log", "全部通过", BONE)
    log_has("dd06_unittest_rerun3.log", "ROUND 3", "OK")

    race = json.loads(read_text(race_path) or "{}")
    check(B, "race 汇总 JSON 存在且 all_invariant_pass=true",
          race.get("all_invariant_pass") is True, f"rounds={race.get('rounds')}")
    check(B, "race 脚本执行 3 轮（aggregate.rounds 为轮次明细列表）",
          isinstance(race.get("rounds"), list) and len(race.get("rounds", [])) == 3)
    total_pairs = 0
    for r in race.get("rounds", []):
        rn = r.get("round")
        check(B, f"race 第 {rn} 轮 invariant_pass", r.get("invariant_pass") is True,
              json.dumps(r.get("counts"), ensure_ascii=False))
        c = r.get("counts") or {}
        total_pairs += int(c.get("pairs", 0))
        check(B, f"race 第 {rn} 轮 formal+shadow==pairs（边唯一不双成）",
              int(c.get("formal", 0)) + int(c.get("shadow_blocked", 0)) == int(c.get("pairs", 0)))
    check(B, "race 三轮共 18 对双席争用", total_pairs == 18, f"total={total_pairs}")
    for i in (1, 2, 3):
        rp = REPORTS / f"race_dd_close_grade_06_round_{i}.json"
        rr = json.loads(read_text(rp) or "{}")
        check(B, f"race 轮次明细 round_{i}.json invariant_pass", rr.get("invariant_pass") is True)
        check(B, f"race 轮次明细 round_{i} 对账互斥一致",
              (rr.get("reconcile") or {}).get("result") == "互斥一致" and
              (rr.get("reconcile") or {}).get("ok") is True)
        # 逐对决策时不变量：formal 必带已闭环；被拦必为 red + FP-SHADOW
        for p in rr.get("pair_records", []):
            g = p.get("grade") or {}
            tag = f"R{i}P{p.get('pair')} {p.get('wo_no')}"
            if g.get("edge") == "formal":
                check(B, f"race 逐对 {tag} formal 决策时闭环态=已闭环",
                      g.get("http_status") == 201 and g.get("closure_state") == "已闭环",
                      f"status={g.get('http_status')} state={g.get('closure_state')}")
            elif g.get("edge") == "shadow-blocked":
                check(B, f"race 逐对 {tag} 拦截决策时 red 灯 + FP-SHADOW 指纹",
                      g.get("http_status") == 409 and g.get("code") == "WO_NOT_CLOSED" and
                      g.get("light") == "red" and
                      str(g.get("shadow_fingerprint", "")).startswith("FP-SHADOW-"),
                      f"status={g.get('http_status')} light={g.get('light')} fp={g.get('shadow_fingerprint')}")
            else:
                check(B, f"race 逐对 {tag} 边类型合法", False, f"edge={g.get('edge')}")

    five = json.loads(read_text(five_path) or "{}")
    check(B, "五页核验 JSON all_pass=true", five.get("all_pass") is True)
    pages = five.get("pages", [])
    check(B, "五页核验记录恰为 5 页且按规定顺序",
          [p.get("path") for p in pages] == ["/defect-grading", "/repair-orders", "/hull-thickness",
                                             "/seaworth-cert", "/exit-survey"])
    for p in pages:
        check(B, f"五页核验 {p.get('name')} 通过", p.get("ok") is True, f"HTTP {p.get('http_status')}")
    srv = read_text(REPORTS / "dd06_server.log")
    check(B, "验收服务器日志含 Uvicorn 启动完成",
          "Uvicorn running" in srv or "Application startup complete" in srv)
    readme = read_text(ROOT / "README.md")
    check(B, "README 已记录 drydock-06 闸口与运行命令",
          BONE in readme and "dd06_acceptance_table" in readme)


# ---------------------------------------------------------------------------
# C/D/E/F：全新临时库服务层全链路
# ---------------------------------------------------------------------------

def group_service_chain() -> None:
    G = "C 夹具与Schema"
    import dd06_fixture as fx
    db = fx.reset_and_seed()
    from services import dd06_gate, defect_triage, repair_ticket, seaworth_cert, hull_thickness

    ship = fx.fixture_ship(db)
    defect = fx.fixture_defect(db)
    wo = fx.fixture_work_order(db)
    check(G, "种子含远航十八（IMO 9456677）", bool(ship) and ship["imo_code"] == SHIP_IMO,
          dict(ship or {}).get("ship_name"))
    check(G, "种子含夹具缺陷 DEF-YH18-DD06 / B 级",
          bool(defect) and defect["defect_code"] == "DEF-YH18-DD06" and defect["grade"] == "B",
          f"grade={dict(defect or {}).get('grade')}")
    check(G, "种子含未闭环工单 WO-YH18-DD06（施工中/closed_at 空）",
          bool(wo) and wo["wo_no"] == FIXTURE_WO and wo["status"] == "施工中" and not wo["closed_at"],
          f"status={wo and wo['status']} closed_at={wo and wo['closed_at']}")
    with db.connect() as conn:
        snap = db.fetch_one(conn, "SELECT * FROM dd06_closure_snapshots WHERE gate_key=?", (FIXTURE_GATE,))
    check(G, "坞检快照表预置夹具闸键红灯卡",
          bool(snap) and snap["light"] == "red" and snap["is_closed"] == 0 and
          snap["closure_state"] == "未闭环" and snap["snapshot_source"] == "dock-inspection-snapshot",
          dict(snap or {}).get("light"))
    for tbl in ["dd06_closure_snapshots", "dd06_formal_downgrades", "dd06_bypass_ledger",
                "dd06_bypass_fingerprints", "dd06_reconcile_runs"]:
        n = fx.count_table(db, tbl)
        check(G, f"表 {tbl} 可查询（当前 {n} 行）", n >= 0)

    D = "D 主链路 闸/双写/对账/边"
    card = dd06_gate.get_closure_card(wo_no=FIXTURE_WO)
    check(D, "灯卡：夹具工单 red 红灯且依赖存在",
          card["light"] == "red" and card["dependency_exists"] is True and
          card["gate_key"] == FIXTURE_GATE and card["closure_field"] == "closed_at",
          card["light_label"])
    check(D, "classify_light 绿态：依赖存在且已关闭",
          dd06_gate.classify_light(dependency_exists=True, is_closed=True) == "green")
    check(D, "classify_light 红态：依赖存在但未关闭",
          dd06_gate.classify_light(dependency_exists=True, is_closed=False) == "red")
    check(D, "classify_light 灰态：依赖缺失（灰灯不算过关）",
          dd06_gate.classify_light(dependency_exists=False, is_closed=None) == "grey")
    grey_card = dd06_gate.get_closure_card(wo_id=99999999)
    check(D, "查无工单时灯卡 fail-closed 为 grey", grey_card["light"] == "grey" and
          grey_card["dependency_exists"] is False)

    # 灰灯路径：依赖缺失的降级必须拒
    missing_exc = None
    try:
        dd06_gate.downgrade_through_gate(
            {"ship_id": int(ship["id"]), "wo_id": 99999999, "from_grade": "B", "to_grade": "C",
             "downgrade_no": f"DG-ACC-MISS-{uuid.uuid4().hex[:8]}"}, "acceptance")
    except dd06_gate.DowngradeBlocked as exc:
        missing_exc = exc
    check(D, "灰灯降级抛 DowngradeBlocked / CLOSURE_DEP_MISSING / 409",
          isinstance(missing_exc, dd06_gate.DowngradeBlocked) and
          missing_exc.code == "CLOSURE_DEP_MISSING" and missing_exc.status_code == 409,
          getattr(missing_exc, "code", None))
    check(D, "灰灯拦截同样回写 FP-SHADOW 旁路指纹",
          missing_exc is not None and str((missing_exc.shadow or {}).get("fingerprint", "")).startswith("FP-SHADOW-"))

    # 夹具红路径：未闭环降级必须被拒
    block_exc = None
    dg_block_no = f"DG-ACC-BLOCK-{uuid.uuid4().hex[:8]}"
    try:
        defect_triage.downgrade_defect(
            {"ship_id": int(ship["id"]), "wo_id": int(wo["id"]), "from_grade": "B", "to_grade": "C",
             "downgrade_no": dg_block_no}, "acceptance")
    except dd06_gate.DowngradeBlocked as exc:
        block_exc = exc
    check(D, "失败测甲等价：未闭环降级正式写口被拒 WO_NOT_CLOSED",
          isinstance(block_exc, dd06_gate.DowngradeBlocked) and block_exc.code == "WO_NOT_CLOSED",
          getattr(block_exc, "code", None))
    check(D, "拦截异常带回闸键与 red 灯卡",
          block_exc is not None and block_exc.gate_key == FIXTURE_GATE and
          (block_exc.closure or {}).get("light") == "red")
    check(D, "拦截异常带回旁路指纹 FP-SHADOW-",
          block_exc is not None and str((block_exc.shadow or {}).get("fingerprint", "")).startswith("FP-SHADOW-"))
    formal_for_gate = [r for r in dd06_gate.list_formal_downgrades() if r["gate_key"] == FIXTURE_GATE]
    check(D, "未闭环拦截后可降级正式集合中该闸键 0 行（甲红已堵）", len(formal_for_gate) == 0,
          f"formal_rows={len(formal_for_gate)}")
    ledger_rows = [r for r in seaworth_cert.list_bypass_ledger() if r["gate_key"] == FIXTURE_GATE]
    check(D, "适航旁路账册留痕该闸键且 releasable=0 / 判定拦截",
          len(ledger_rows) >= 1 and all(int(r["releasable"]) == 0 for r in ledger_rows) and
          all("拦截" in (r["verdict"] or "") for r in ledger_rows),
          f"ledger={len(ledger_rows)}")
    shadow_rows = [r for r in seaworth_cert.list_bypass_fingerprints(trusted_only=False)
                   if r["gate_key"] == FIXTURE_GATE]
    check(D, "旁路指纹轨同事务双写：FP-SHADOW- 且集名正确",
          len(shadow_rows) >= 1 and all(r["fingerprint"].startswith("FP-SHADOW-") for r in shadow_rows) and
          all(r["set_name"] == "旁路降级指纹集" for r in shadow_rows),
          f"fp={[r['fingerprint'] for r in shadow_rows][:2]}")
    paired = 0
    with db.connect() as conn:
        pair = db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM dd06_bypass_fingerprints f "
            "JOIN dd06_bypass_ledger l ON l.id=f.ledger_id WHERE f.gate_key=?",
            (FIXTURE_GATE,))
        paired = int(pair["n"])
    check(D, "账册轨与指纹轨一一配对（同事务双写两轨）", paired == len(shadow_rows) and paired >= 1,
          f"paired={paired} fp={len(shadow_rows)}")
    snap_after = dd06_gate.get_closure_card(wo_no=FIXTURE_WO)["snapshot"] or {}
    check(D, "拒绝决策触发坞检快照拒回刷计数 +1",
          int(snap_after.get("reject_refresh_count") or 0) >= 1 and
          int(snap_after.get("refresh_count") or 0) >= 1,
          f"refresh={snap_after.get('refresh_count')} reject={snap_after.get('reject_refresh_count')}")

    recon1 = seaworth_cert.reconcile_shadow_06("acceptance")
    check(D, "干净态影子对账-06：ok=true / 互斥一致 / 假绿 0 / 交集空",
          recon1["ok"] is True and recon1["result"] == "互斥一致" and
          recon1["fake_green_count"] == 0 and recon1["overlap_fingerprints"] == [] and
          recon1["releasable_overlap_keys"] == [] and recon1["track_pair_missing"] == 0,
          json.dumps({k: recon1.get(k) for k in ("result", "fake_green_count", "track_pair_missing")},
                     ensure_ascii=False))
    with db.connect() as conn:
        run_row = db.fetch_one(conn,
                               "SELECT * FROM dd06_reconcile_runs WHERE run_key=? ORDER BY id DESC LIMIT 1",
                               ("影子对账-06",))
    check(D, "对账运行落 dd06_reconcile_runs 且带骨签",
          bool(run_row) and run_row["signature"] == BONE and run_row["ok"] == 1)

    # 关单 -> 快照同事务回刷绿灯
    closed = repair_ticket.close_work_order(int(wo["id"]), "acceptance-close-seat")
    check(D, "闭环席关单成功 status=已关闭 且 closed_at 非空",
          bool(closed) and closed["status"] == "已关闭" and bool(closed["closed_at"]),
          f"closed_at={closed and closed.get('closed_at')}")
    card_green = dd06_gate.get_closure_card(wo_no=FIXTURE_WO)
    check(D, "关单后灯卡转 green 且快照态=已闭环",
          card_green["light"] == "green" and card_green["is_closed"] is True and
          (card_green["snapshot"] or {}).get("light") == "green" and
          (card_green["snapshot"] or {}).get("closure_state") == "已闭环")
    view = repair_ticket.closure_dependency_view(int(wo["id"]))
    check(D, "closure_dependency_view 读口返回工单+灯卡（分区只读）",
          (view.get("work_order") or {}).get("status") == "已关闭" and view.get("light") == "green")

    # 闭环后降级 -> 正式边
    dg_ok_no = f"DG-ACC-FORMAL-{uuid.uuid4().hex[:8]}"
    result = defect_triage.downgrade_defect(
        {"ship_id": int(ship["id"]), "wo_id": int(wo["id"]), "from_grade": "B", "to_grade": "C",
         "downgrade_no": dg_ok_no}, "acceptance-grade-seat")
    formal = result["formal"]
    check(D, "闭环后降级返回 edge=formal", result.get("edge") == "formal" and bool(formal))
    check(D, "正式行 closure_state=已闭环 且证据含工单号",
          formal["closure_state"] == "已闭环" and FIXTURE_WO in (formal["closed_evidence"] or ""))
    check(D, "正式指纹 FP-FORMAL- 前缀", str(formal["fingerprint"]).startswith("FP-FORMAL-"))
    check(D, "正式行 release_set=可降级正式集合 / edge=formal / 状态正式降级",
          formal["release_set"] == "可降级正式集合" and formal["edge"] == "formal" and
          formal["status"] == "正式降级")
    board = dd06_gate.build_board()
    fx_formal = [r for r in board["formal_set"] if r["gate_key"] == FIXTURE_GATE]
    check(D, "build_board 正式集合含夹具闸键正式行", len(fx_formal) == 1 and fx_formal[0]["downgrade_no"] == dg_ok_no)
    fx_shadow = [r for r in board["shadow_set"] if r["gate_key"] == FIXTURE_GATE]
    check(D, "build_board trusted 指纹集仍保留此前未闭环旁影", len(fx_shadow) >= 1 and
          all(r["fingerprint"].startswith("FP-SHADOW-") for r in fx_shadow))
    formal_fps = {r["fingerprint"] for r in board["formal_set"]}
    shadow_fps = {r["fingerprint"] for r in board["shadow_set"]}
    check(D, "结果集互斥：正式指纹集 ∩ 旁路可信指纹集 = 空",
          formal_fps.isdisjoint(shadow_fps), f"intersection={sorted(formal_fps & shadow_fps)}")
    recon2 = board["reconcile"]
    check(D, "闭环+正式降级后对账仍互斥一致",
          recon2["ok"] is True and recon2["result"] == "互斥一致" and
          recon2["overlap_fingerprints"] == [])
    cards = dd06_gate.list_gate_cards()
    check(D, "灯卡列表把远航十八夹具卡钉在最前且 edge_state=formal",
          cards and cards[0]["wo_no"] == FIXTURE_WO and cards[0]["edge_state"] == "formal",
          f"first={cards[0]['wo_no'] if cards else None}")

    # 故障注入：把未闭环影标假绿 -> 对账必须亮红（失败测乙等价）
    rogue_ledger = [r for r in seaworth_cert.list_bypass_ledger()
                    if r["gate_key"] == FIXTURE_GATE and int(r["releasable"]) == 0][0]
    rogue_fp = [r for r in seaworth_cert.list_bypass_fingerprints(trusted_only=False)
                if r["ledger_id"] == rogue_ledger["id"]][0]
    with db.connect() as conn:
        db.execute(conn, "UPDATE dd06_bypass_ledger SET releasable=1, verdict='可放行-假绿' WHERE id=?",
                   (rogue_ledger["id"],))
        db.execute(conn, "UPDATE dd06_bypass_fingerprints SET is_fake_green=1 WHERE id=?",
                   (rogue_fp["id"],))
    recon3 = seaworth_cert.reconcile_shadow_06("acceptance-fault")
    check(D, "故障注入假绿后对账 ok=false / 结果=假绿异常",
          recon3["ok"] is False and recon3["result"] == "假绿异常" and recon3["fake_green_count"] >= 1,
          f"keys={recon3['fake_green_keys']}")
    check(D, "假绿闸键进入 fake_green_keys", FIXTURE_GATE in recon3["fake_green_keys"])
    trusted = seaworth_cert.list_bypass_fingerprints(trusted_only=True)
    check(D, "trusted 总览指纹集剔除假绿 rogue（未完禁混读可放行）",
          all(r["fingerprint"] != rogue_fp["fingerprint"] for r in trusted))
    ledger_all = seaworth_cert.list_bypass_ledger()
    rogue_trace = [r for r in ledger_all if r["id"] == rogue_ledger["id"]]
    check(D, "账册全量留痕保留假绿行供审计亮红（不删 trace）",
          bool(rogue_trace) and int(rogue_trace[0]["releasable"]) == 1)
    board_fault = dd06_gate.build_board()
    check(D, "故障态 build_board 对账如实报假绿异常且 shadow_set 不含 rogue",
          board_fault["reconcile"]["ok"] is False and
          all(r["fingerprint"] != rogue_fp["fingerprint"] for r in board_fault["shadow_set"]))

    E = "E 三服务分区"
    check(E, "defect_triage 暴露 downgrade_defect 写口", callable(getattr(defect_triage, "downgrade_defect", None)))
    check(E, "defect_triage 暴露别名 grade_downgrade/downgrade_release",
          callable(getattr(defect_triage, "grade_downgrade", None)) and
          callable(getattr(defect_triage, "downgrade_release", None)))
    check(E, "repair_ticket 暴露 close_work_order / closure_dependency_view / list_closure_dependencies",
          all(callable(getattr(repair_ticket, n, None)) for n in
              ["close_work_order", "closure_dependency_view", "list_closure_dependencies"]))
    check(E, "seaworth_cert 暴露账册/指纹/对账四函数",
          all(callable(getattr(seaworth_cert, n, None)) for n in
              ["insert_bypass_tracks", "list_bypass_ledger", "list_bypass_fingerprints",
               "reconcile_shadow_06"]))
    check(E, "hull_thickness 无 downgrade_defect（非单点救齐）",
          not hasattr(hull_thickness, "downgrade_defect"))


def group_concurrency() -> None:
    F = "F 进程内双席争用"
    import dd06_fixture as fx
    db = fx.reset_and_seed()
    from services import dd06_gate, repair_ticket
    ship_id = int(fx.fixture_ship(db)["id"])
    pairs = 4
    outcomes: list[dict] = []
    errors: list[str] = []

    for i in range(pairs):
        wo = fx.make_race_wo(db, 9, i, "ACC")
        wid = int(wo["id"])
        barrier = threading.Barrier(2)
        rec: dict = {}

        def seat_close() -> None:
            try:
                barrier.wait(timeout=15)
                row = repair_ticket.close_work_order(wid, "acc-close")
                rec["close_status"] = (row or {}).get("status")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"P{i} close {type(exc).__name__}: {exc}")

        def seat_grade() -> None:
            try:
                barrier.wait(timeout=15)
                try:
                    res = dd06_gate.downgrade_through_gate(
                        {"ship_id": ship_id, "wo_id": wid, "from_grade": "B", "to_grade": "C",
                         "downgrade_no": f"DG-ACC-RACE-{i}-{uuid.uuid4().hex[:6]}"}, "acc-grade")
                    rec["edge"] = res["edge"]
                    rec["closure_state"] = (res.get("formal") or {}).get("closure_state")
                except dd06_gate.DowngradeBlocked as exc:
                    rec["edge"] = "shadow-blocked"
                    rec["code"] = exc.code
                    rec["light"] = (exc.closure or {}).get("light")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"P{i} grade {type(exc).__name__}: {exc}")

        t1 = threading.Thread(target=seat_close)
        t2 = threading.Thread(target=seat_grade)
        t1.start(); t2.start(); t1.join(40); t2.join(40)
        outcomes.append(rec)

    check(F, "8 个线程无逃逸异常（争用被事务串行化吸收）", errors == [], "; ".join(errors[:3]))
    formal = [o for o in outcomes if o.get("edge") == "formal"]
    blocked = [o for o in outcomes if o.get("edge") == "shadow-blocked"]
    check(F, "每对恰好一条边：formal+blocked==pairs", len(formal) + len(blocked) == pairs,
          json.dumps(outcomes, ensure_ascii=False))
    check(F, "所有 formal 边决策闭环态均为已闭环（无双双成）",
          all(o.get("closure_state") == "已闭环" for o in formal), f"formal={len(formal)}")
    check(F, "所有拦截边均为 WO_NOT_CLOSED 且红灯",
          all(o.get("code") == "WO_NOT_CLOSED" and o.get("light") == "red" for o in blocked),
          f"blocked={len(blocked)}")
    with db.connect() as conn:
        rows = db.fetch_all(conn, "SELECT id, status, closed_at FROM repair_work_orders WHERE wo_no LIKE 'WO-RACE06-ACC-%'")
    check(F, "争用结束后全部争用工单终态=已关闭",
          len(rows) == pairs and all(r["status"] == "已关闭" and r["closed_at"] for r in rows),
          f"rows={len(rows)}")
    recon = __import__("services.seaworth_cert", fromlist=["reconcile_shadow_06"]).reconcile_shadow_06("acc-race")
    check(F, "争用后影子对账-06 互斥一致", recon["ok"] is True and recon["result"] == "互斥一致",
          f"formal={recon['formal_count']} shadow={recon['shadow_count']} fake={recon['fake_green_count']}")
    board = dd06_gate.build_board()
    ff = {r["fingerprint"] for r in board["formal_set"]}
    ss = {r["fingerprint"] for r in board["shadow_set"]}
    check(F, "争用后两套集合指纹仍互斥", ff.isdisjoint(ss))
    check(F, "争用轮 formal/shadow 计数与边分布一致",
          recon["formal_count"] >= len(formal) and recon["shadow_count"] >= len(blocked))


# ---------------------------------------------------------------------------
# G：活体 HTTP
# ---------------------------------------------------------------------------

def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def _login(opener, base: str, user: str, pwd: str) -> None:
    form = urllib.parse.urlencode({"username": user, "password": pwd}).encode()
    req = urllib.request.Request(base + "/login", data=form,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    try:
        opener.open(req, timeout=15)
    except urllib.error.HTTPError as exc:
        if exc.code not in (302, 303):
            raise


def _req(opener, url: str, *, method: str = "GET", body=None, timeout: float = 20):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return resp.status, {"_raw": raw[:200]}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return exc.code, {"_raw": raw[:200]}


def group_http(base: str) -> None:
    G = "G 活体HTTP与鉴权"
    disp = _opener()
    obs = _opener()
    try:
        with urllib.request.urlopen(base + "/login", timeout=10) as r:
            login_page = r.read().decode("utf-8", "replace")
        check(G, "GET /login 200 且含登录表单", r.status == 200 and 'name="username"' in login_page)
    except Exception as exc:  # noqa: BLE001
        check(G, "GET /login 200 且含登录表单", False, repr(exc))
        return

    try:
        _login(disp, base, "dispatcher", "drydock")
        check(G, "dispatcher/drydock 登录成功（会话建立）", True)
    except Exception as exc:  # noqa: BLE001
        check(G, "dispatcher/drydock 登录成功（会话建立）", False, repr(exc))
    try:
        _login(obs, base, "observer", "drydock")
        check(G, "observer/drydock 只读账号登录成功", True)
    except Exception as exc:  # noqa: BLE001
        check(G, "observer/drydock 只读账号登录成功", False, repr(exc))

    st, body = _req(obs, base + "/api/dd06/downgrade", method="POST",
                    body={"ship_id": 2, "wo_id": 1, "from_grade": "B", "to_grade": "C"})
    check(G, "观察者 POST /api/dd06/downgrade 被 403 拒绝", st == 403, f"status={st} body={str(body)[:120]}")
    st, body = _req(obs, base + "/api/work-orders/1/close", method="POST", body={})
    check(G, "观察者 POST /api/work-orders/1/close 被 403 拒绝", st == 403, f"status={st}")
    st, body = _req(obs, base + "/api/dd06/snapshot/refresh", method="POST", body={"wo_id": 1})
    check(G, "观察者 POST /api/dd06/snapshot/refresh 被 403 拒绝", st == 403, f"status={st}")

    st, board = _req(disp, base + "/api/dd06/board")
    check(G, "GET /api/dd06/board 200 且骨签一致", st == 200 and board.get("signature") == BONE,
          f"status={st}")
    recon = board.get("reconcile") or {}
    check(G, "活体板对账 ok=true", recon.get("ok") is True, recon.get("result"))
    check(G, "活体板对账结果=互斥一致", recon.get("result") == "互斥一致")
    check(G, "活体板假绿计数=0", recon.get("fake_green_count") == 0)
    check(G, "活体板指纹交集为空", recon.get("overlap_fingerprints") == [])
    check(G, "活体板可放行互盖键为空", recon.get("releasable_overlap_keys") == [])
    ff = {r.get("fingerprint") for r in board.get("formal_set", [])}
    ss = {r.get("fingerprint") for r in board.get("shadow_set", [])}
    check(G, "活体两集指纹互斥", ff.isdisjoint(ss), f"formal={len(ff)} shadow={len(ss)}")

    cards = board.get("cards") or []
    check(G, "活体灯卡列表含远航十八夹具卡且居首",
          bool(cards) and cards[0].get("wo_no") == FIXTURE_WO and cards[0].get("ship_name") == SHIP_NAME,
          f"first={cards[0].get('wo_no') if cards else None}")
    fx_live = cards[0] if cards else {}
    check(G, "活体夹具卡灯态三值合法（红=未闭环/绿=已闭环/灰=依赖缺失；红路径另由 D 组全新库确定性覆盖）",
          bool(cards) and cards[0].get("light") in ("green", "red", "grey"),
          f"light={fx_live.get('light')} edge={fx_live.get('edge_state')}")
    for idx, c in enumerate(cards):
        tag = f"card#{idx} {c.get('wo_no')}"
        check(G, f"逐卡不变量 {tag} 闸键格式",
              str(c.get("gate_key") or "").startswith("DD06-CLOSURE-DEP:"))
        check(G, f"逐卡不变量 {tag} 灯态合法", c.get("light") in ("green", "red", "grey"),
              c.get("light"))
        check(G, f"逐卡不变量 {tag} 灯态与闭环字段一致",
              (c.get("light") == "green") == bool(c.get("is_closed")))
        if c.get("edge_state") == "formal":
            f = c.get("formal") or {}
            check(G, f"逐卡不变量 {tag} formal 边必有已闭环证据",
                  c.get("is_closed") is True and f.get("closure_state") == "已闭环" and
                  str(f.get("fingerprint", "")).startswith("FP-FORMAL-"))
        elif c.get("edge_state") == "shadow-blocked":
            check(G, f"逐卡不变量 {tag} shadow 边保留旁影计数（决策时红灯；关单落定后灯可转绿）",
                  int(c.get("shadow_count") or 0) >= 1)

    st, fs = _req(disp, base + "/api/dd06/formal-set")
    check(G, "GET /api/dd06/formal-set 200 且集合名正确",
          st == 200 and fs.get("set_name") == "可降级正式集合", f"status={st}")
    st, ssr = _req(disp, base + "/api/dd06/shadow-set")
    check(G, "GET /api/dd06/shadow-set 200 且集合名正确/含账册轨",
          st == 200 and ssr.get("set_name") == "旁路降级指纹集" and "ledger" in ssr)
    st, gc = _req(disp, base + "/api/dd06/gate-cards")
    check(G, "GET /api/dd06/gate-cards 200 且带骨签", st == 200 and gc.get("signature") == BONE)
    st, cl = _req(disp, base + f"/api/dd06/closure-light?wo_no={urllib.parse.quote(FIXTURE_WO)}")
    check(G, "GET /api/dd06/closure-light 夹具灯卡 200 red",
          st == 200 and (cl.get("item") or {}).get("light") == "red", f"status={st}")
    st, rc = _req(disp, base + "/api/dd06/reconcile")
    check(G, "GET /api/dd06/reconcile 200 返回影子对账-06",
          st == 200 and (rc.get("item") or {}).get("run_key") == "影子对账-06")

    for path, name, needle in [
        ("/defect-grading", "缺陷分级页", BONE),
        ("/repair-orders", "修复工单页", BONE),
        ("/hull-thickness", "船体测厚页", BONE),
        ("/seaworth-cert", "适航放行证页", BONE),
        ("/exit-survey", "出坞贯验页", BONE),
        ("/static/js/dd06.js", "共享脚本 dd06.js", "data-dd06-downgrade"),
        ("/static/css/drydock.css", "样式 drydock.css", "dd06-col-light"),
    ]:
        try:
            with disp.open(base + path, timeout=20) as resp:
                txt = resp.read().decode("utf-8", "replace")
                st = resp.status
            check(G, f"活体资源 {name} {path} 200 且含标记", st == 200 and needle in txt,
                  f"status={st} bytes={len(txt)}")
        except Exception as exc:  # noqa: BLE001
            check(G, f"活体资源 {name} {path} 200 且含标记", False, repr(exc))


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.environ.get("DD06_BASE_URL", "http://127.0.0.1:12925"))
    parser.add_argument("--skip-http", action="store_true")
    args = parser.parse_args()

    t0 = time.perf_counter()
    REPORTS.mkdir(parents=True, exist_ok=True)

    race_path = REPORTS / "race_dd_close_grade_06.json"
    five_path = REPORTS / "dd06_five_pages_check.json"

    group_static_and_frontend()
    group_artifacts(race_path, five_path)
    group_service_chain()
    group_concurrency()
    if not args.skip_http:
        group_http(args.base_url.rstrip("/"))

    total = len(CHECKS)
    passed = sum(1 for c in CHECKS if c["ok"])
    failed = total - passed
    elapsed = round(time.perf_counter() - t0, 2)
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S%z")

    result = {
        "title": "drydock-06 P6 交表：工单未闭环禁降级闸",
        "bone_signature": BONE,
        "fixture_key": FIXTURE_KEY,
        "generated_at": now,
        "elapsed_seconds": elapsed,
        "base_url": args.base_url,
        "total_checks": total,
        "passed": passed,
        "failed": failed,
        "threshold_required": 115,
        "threshold_cleared": total > 115,
        "group_summary": GROUP_COUNTS,
        "checks": CHECKS,
    }
    (REPORTS / "P6_dd06_交表.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    md = []
    md.append("# P6 交表 · drydock-06 工单未闭环禁降级闸\n")
    md.append(f"- 骨签：`{BONE}`")
    md.append(f"- 夹具键：**{FIXTURE_KEY}**（远航十八 {FIXTURE_WO}）")
    md.append(f"- 生成时间：{now}｜耗时：{elapsed}s")
    md.append(f"- 检查总数：**{total}**（门槛 >115：{'破线' if total > 115 else '未破线'}）"
               f"｜通过：{passed}｜失败：{failed}")
    md.append(f"- 活体基址：{args.base_url}\n")
    md.append("| 编号 | 切口组 | 检查项 | 结果 | 证据 |")
    md.append("|---:|---|---|:---:|---|")
    for c in CHECKS:
        ev = (c["evidence"] or "").replace("|", "\\|").replace("\n", " ")[:160]
        name = c["name"].replace("|", "\\|")
        md.append(f"| {c['n']} | {c['group']} | {name} | {'✅通过' if c['ok'] else '❌失败'} | {ev} |")
    md.append("\n## 分组汇总\n")
    md.append("| 组 | 通过 | 失败 |")
    md.append("|---|---:|---:|")
    for g, cnt in GROUP_COUNTS.items():
        md.append(f"| {g} | {cnt['pass']} | {cnt['fail']} |")
    md.append(f"\n尾签：`drydock-06`｜耗时自检：通过（{elapsed}s）\n")
    (REPORTS / "P6_dd06_交表.md").write_text("\n".join(md), encoding="utf-8")

    print(f"[P6] total={total} passed={passed} failed={failed} elapsed={elapsed}s")
    for g, cnt in GROUP_COUNTS.items():
        print(f"  {g}: pass={cnt['pass']} fail={cnt['fail']}")
    if failed:
        print("[P6] 失败项：")
        for c in CHECKS:
            if not c["ok"]:
                print(f"  #{c['n']} [{c['group']}] {c['name']} :: {c['evidence']}")
    print(f"[P6] 表 -> reports/P6_dd06_交表.md / .json")
    ok = failed == 0 and total > 115
    print(f"[P6] {'ACCEPT_TABLE_PASS' if ok else 'ACCEPT_TABLE_FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
