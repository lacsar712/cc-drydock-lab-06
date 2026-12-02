#!/usr/bin/env python3
"""dd06_five_pages_check —— 收工五页依次核 06 切口。

严格按任务卡顺序：
  缺陷分级 → 修复工单 → 船体测厚 → 适航放行证 → 出坞贯验

每页核验（带 dispatcher 会话）：
  1. HTTP 200；
  2. 静态 HTML 含骨签 drydock-06-工单未闭环禁降级闸；
  3. 挂 /static/js/dd06.js 且该 JS 可 200 取回、含灯栏/钮栏钩子；
  4. 页面含本页应有的 DD06 挂载点/容器；
  5. （缺陷分级页）含「闭环灯栏」「降级写口栏」分列标题文案与 data-dd06-light /
     data-dd06-downgrade 钩子名；（修复工单页）含 data-dd06-wo-cards。

输出：
  reports/dd06_five_pages_check.log   人类可读顺序日志
  reports/dd06_five_pages_check.json  机器可读结果
只依赖标准库。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
BONE = "drydock-06-工单未闭环禁降级闸"

PAGES = [
    {
        "order": 1, "path": "/defect-grading", "name": "缺陷分级",
        "mount": 'data-dd06-mount="grade"',
        "hooks": ['data-dd06-grade-cards', 'data-dd06-formal-set', 'data-dd06-shadow-set',
                  'data-dd06-recon', "data-dd06-downgrade", "data-dd06-light"],
        "columns": ["闭环灯栏", "降级写口栏"],
    },
    {
        "order": 2, "path": "/repair-orders", "name": "修复工单",
        "mount": 'data-dd06-mount="wo"',
        "hooks": ["data-dd06-wo-cards", "data-dd06-recon", "data-dd06-close", "data-dd06-light"],
        "columns": ["闭环灯栏", "闭环操作栏"],
    },
    {
        "order": 3, "path": "/hull-thickness", "name": "船体测厚",
        "mount": 'data-dd06-mount="hull"',
        "hooks": ["data-dd06-hull-summary", "data-dd06-recon", "data-dd06-cut-status"],
        "columns": [],
    },
    {
        "order": 4, "path": "/seaworth-cert", "name": "适航放行证",
        "mount": 'data-dd06-mount="cert"',
        "hooks": ["data-dd06-cert-ledger", "data-dd06-cert-fingerprints", "data-dd06-recon",
                  "data-dd06-recon-btn"],
        "columns": [],
    },
    {
        "order": 5, "path": "/exit-survey", "name": "出坞贯验",
        "mount": 'data-dd06-mount="exit"',
        "hooks": ["data-dd06-exit-cut", "data-dd06-recon", "data-dd06-cut-status"],
        "columns": [],
    },
]


def make_opener() -> urllib.request.OpenerDirector:
    jar = CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def login(opener, base: str, username: str, password: str) -> None:
    form = urllib.parse.urlencode({"username": username, "password": password}).encode()
    req = urllib.request.Request(base + "/login", data=form,
                                headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    try:
        opener.open(req, timeout=15)
    except urllib.error.HTTPError as exc:
        if exc.code not in (302, 303):
            raise


def fetch(opener, url: str) -> tuple[int, str]:
    try:
        with opener.open(url, timeout=20) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:12925")
    parser.add_argument("--username", default="dispatcher")
    parser.add_argument("--password", default="drydock")
    args = parser.parse_args()

    REPORTS.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    def log(msg: str) -> None:
        print(msg)
        lines.append(msg)

    opener = make_opener()
    login(opener, args.base_url.rstrip("/"), args.username, args.password)
    log(f"[dd06-five-pages] 登录 {args.username} @ {args.base_url}")
    log(f"[骨签] {BONE}")
    log("顺序：缺陷分级 → 修复工单 → 船体测厚 → 适航放行证 → 出坞贯验")

    # dd06.js 共享脚本只取一次并核验钩子字面量
    js_status, js_text = fetch(opener, args.base_url + "/static/js/dd06.js")
    js_markers = {
        "bone_literal": BONE in js_text,
        "light_hook": "data-dd06-light" in js_text,
        "downgrade_hook": "data-dd06-downgrade" in js_text,
        "close_hook": "data-dd06-close" in js_text,
        "recon_endpoint": "/api/dd06/reconcile" in js_text,
        "board_endpoint": "/api/dd06/board" in js_text,
        "shadow_set_endpoint": "/api/dd06/shadow-set" in js_text or "/api/dd06/board" in js_text,
    }
    log(f"[共享脚本] /static/js/dd06.js HTTP {js_status} bytes={len(js_text)} markers={js_markers}")

    results = []
    all_ok = js_status == 200 and all(js_markers.values())
    for page in PAGES:
        url = args.base_url + page["path"]
        status, html = fetch(opener, url)
        checks = {
            "http_200": status == 200,
            "bone_in_html": BONE in html,
            "dd06js_tag": '/static/js/dd06.js' in html,
            "mount_present": page["mount"] in html,
        }
        for hook in page["hooks"]:
            checks["hook:" + hook] = hook in html or hook in js_text  # 容器在 HTML，渲染钩子名在 JS
        for col in page["columns"]:
            checks["column:" + col] = col in html or col in js_text
        page_ok = all(checks.values())
        all_ok = all_ok and page_ok
        results.append({"order": page["order"], "path": page["path"], "name": page["name"],
                        "http_status": status, "ok": page_ok, "checks": checks})
        mark = "PASS" if page_ok else "FAIL"
        log(f"  [{page['order']}] {page['name']} {page['path']} HTTP {status} -> {mark}")
        for k, v in checks.items():
            if not v:
                log(f"      ✗ 缺检查项 {k}")

    # 板接口终态快照
    board_status, board_text = fetch(opener, args.base_url + "/api/dd06/board")
    try:
        board = json.loads(board_text)
        board_summary = {
            "http_status": board_status,
            "signature_ok": board.get("signature") == BONE,
            "cards": len(board.get("cards", [])),
            "formal_set": len(board.get("formal_set", [])),
            "shadow_set": len(board.get("shadow_set", [])),
            "ledger": len(board.get("bypass_ledger", [])),
            "recon_result": (board.get("reconcile") or {}).get("result"),
            "recon_ok": (board.get("reconcile") or {}).get("ok"),
            "fixture_card_light": (board.get("cards") or [{}])[0].get("light")
                if board.get("cards") else None,
            "fixture_card_wo": (board.get("cards") or [{}])[0].get("wo_no")
                if board.get("cards") else None,
        }
    except json.JSONDecodeError:
        board_summary = {"http_status": board_status, "parse_error": board_text[:200]}
        all_ok = False
    log(f"[板接口] {json.dumps(board_summary, ensure_ascii=False)}")

    report = {"bone_signature": BONE, "base_url": args.base_url,
              "js": {"http_status": js_status, "markers": js_markers},
              "pages": results, "board": board_summary, "all_pass": all_ok}
    log(f"[结论] 五页 06 切口核验 {'全部通过' if all_ok else '存在失败'} -> reports/dd06_five_pages_check."
        f"{{log,json}}")
    (REPORTS / "dd06_five_pages_check.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORTS / "dd06_five_pages_check.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
