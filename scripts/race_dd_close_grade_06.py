#!/usr/bin/env python3
"""race_dd_close_grade_06 —— 关单席 × 缺陷分级降级席 同窗并发双请求。

钉死主链路：drydock-06-工单未闭环禁降级闸。

双席：
  A 席「工单闭环席」  POST /api/work-orders/{wo_id}/close
  B 席「缺陷分级席」  POST /api/dd06/downgrade（工单未闭环禁降级闸写口）

每一对工单先用写接口建成「远航十八」名下未闭环工单，再用 Barrier 让
两个请求同刻发出。服务端用 BEGIN IMMEDIATE 把关单与降级闸事务串行化，
本脚本逐对核验不变量：
  - 降级 formal(201) 时，决策闭环态必须是「已闭环」；
  - 降级被拦(409 WO_NOT_CLOSED) 时必须带回红灯卡与旁路指纹；
  - 每对恰好一条边（formal + shadow == pairs），不得双成互盖；
  - 每轮后联查 /api/dd06/reconcile（影子对账-06）：ok、假绿 0、交集空。

用法：
  python3 scripts/race_dd_close_grade_06.py \
      --base-url http://127.0.0.1:12925 --rounds 3 --pairs 6

只依赖标准库。
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

BONE_SIGNATURE = "drydock-06-工单未闭环禁降级闸"
RACE_KEY = "race_dd_close_grade_06"
SHIP_YUANHANG18_ID = 2  # 种子中远航十八（IMO 9456677）


def _http_request(url: str, *, method: str = "GET", body: dict | None = None,
                  cookie: str | None = None, timeout: float = 30.0) -> tuple[int, dict]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return exc.code, {"error": raw[:300]}


def login(base_url: str, username: str, password: str) -> str:
    """表单登录并取回 session cookie（双席共用同一写账号会话）。"""
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    form = urllib.parse.urlencode({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/login", data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST",
    )
    try:
        opener.open(req, timeout=15)
    except urllib.error.HTTPError as exc:
        # 303 重定向通常被 opener 自动跟随；若落到 4xx/5xx 则抛出
        if exc.code not in (303, 302):
            raise
    for cookie in jar:
        if cookie.name == "session":
            return f"session={cookie.value}"
    raise RuntimeError("登录后未取得 session cookie")


def run_round(base_url: str, cookie: str, run_id: str, round_idx: int, pairs: int) -> dict:
    violations: list[str] = []
    pair_records: list[dict] = []

    for i in range((pairs)):
        wo_no = f"WO-RACE06-{run_id}-R{round_idx}-P{i}"
        dg_no = f"DG-RACE06-{run_id}-R{round_idx}-P{i}"
        created_status, created = _http_request(
            f"{base_url}/api/work-orders",
            method="POST",
            body={
                "ship_id": SHIP_YUANHANG18_ID,
                "wo_no": wo_no,
                "trade": "船体",
                "scope_text": f"{RACE_KEY} 双席争用 R{round_idx}P{i}",
                "status": "施工中",
            },
            cookie=cookie,
        )
        if created_status != 201 or not created.get("ok"):
            violations.append(f"R{round_idx}P{i} 建单失败 status={created_status} body={created}")
            continue
        wid = int(created["item"]["id"])
        gate_key = f"DD06-CLOSURE-DEP:{wo_no}"

        barrier = threading.Barrier(2)
        seats: list[dict] = []

        def seat_close() -> None:
            barrier.wait(timeout=15)
            t0 = time.perf_counter()
            status, body = _http_request(
                f"{base_url}/api/work-orders/{wid}/close", method="POST", body={}, cookie=cookie
            )
            seats.append({
                "seat": "工单闭环席", "request": f"POST /api/work-orders/{wid}/close",
                "http_status": status, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                "ok": bool(body.get("ok")), "wo_status": (body.get("item") or {}).get("status"),
                "error": body.get("error"),
            })

        def seat_grade() -> None:
            barrier.wait(timeout=15)
            t0 = time.perf_counter()
            status, body = _http_request(
                f"{base_url}/api/dd06/downgrade",
                method="POST",
                body={"ship_id": SHIP_YUANHANG18_ID, "wo_id": wid,
                      "from_grade": "B", "to_grade": "C", "downgrade_no": dg_no},
                cookie=cookie,
            )
            rec = {
                "seat": "缺陷分级降级席", "request": "POST /api/dd06/downgrade",
                "http_status": status, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                "gate_key": body.get("gate_key") or gate_key,
                "error": body.get("error"),
            }
            if status == 201 and body.get("edge") == "formal":
                rec["edge"] = "formal"
                rec["closure_state"] = (body.get("item") or {}).get("closure_state")
                rec["fingerprint"] = (body.get("item") or {}).get("fingerprint")
                if rec["closure_state"] != "已闭环":
                    violations.append(f"R{round_idx}P{i} formal 但闭环态={rec['closure_state']}（双成）")
            elif status == 409 and body.get("code") == "WO_NOT_CLOSED":
                rec["edge"] = "shadow-blocked"
                rec["code"] = body.get("code")
                rec["light"] = (body.get("closure") or {}).get("light")
                rec["shadow_fingerprint"] = (body.get("shadow") or {}).get("fingerprint")
                if rec["light"] != "red":
                    violations.append(f"R{round_idx}P{i} 被拦但灯态={rec['light']}（应为 red）")
                if not rec.get("shadow_fingerprint", "").startswith("FP-SHADOW-"):
                    violations.append(f"R{round_idx}P{i} 拦截未回旁路指纹")
            else:
                rec["edge"] = "unexpected"
                violations.append(f"R{round_idx}P{i} 降级返回异常 status={status} body={body}")
            seats.append(rec)

        t1 = threading.Thread(target=seat_close, name=f"close-R{round_idx}P{i}")
        t2 = threading.Thread(target=seat_grade, name=f"grade-R{round_idx}P{i}")
        t1.start(); t2.start()
        t1.join(timeout=40); t2.join(timeout=40)
        if t1.is_alive() or t2.is_alive():
            violations.append(f"R{round_idx}P{i} 并发线程超时")

        close_rec = next((s for s in seats if s["seat"] == "工单闭环席"), None)
        grade_rec = next((s for s in seats if s["seat"] == "缺陷分级降级席"), None)
        if not close_rec or close_rec["http_status"] != 200 or close_rec.get("wo_status") != "已关闭":
            violations.append(f"R{round_idx}P{i} 关单席未成功闭环: {close_rec}")
        if grade_rec is None:
            violations.append(f"R{round_idx}P{i} 降级席无响应记录")
        pair_records.append({"pair": i, "wo_id": wid, "wo_no": wo_no, "dg_no": dg_no,
                             "close": close_rec, "grade": grade_rec})

    # 联查影子对账-06 + 两套集合
    _, recon_body = _http_request(f"{base_url}/api/dd06/reconcile", cookie=cookie)
    recon = recon_body.get("item") or {}
    _, formal_body = _http_request(f"{base_url}/api/dd06/formal-set", cookie=cookie)
    _, shadow_body = _http_request(f"{base_url}/api/dd06/shadow-set", cookie=cookie)

    grades = [p["grade"] for p in pair_records if p.get("grade")]
    formal_n = sum(1 for g in grades if g.get("edge") == "formal")
    shadow_n = sum(1 for g in grades if g.get("edge") == "shadow-blocked")
    if formal_n + shadow_n != len(pair_records):
        violations.append(f"轮次 R{round_idx} 边计数 {formal_n}+{shadow_n} != {len(pair_records)}（边不唯一）")
    if not recon.get("ok"):
        violations.append(f"影子对账-06 未互斥一致: ok={recon.get('ok')} result={recon.get('result')} "
                          f"fake_green={recon.get('fake_green_count')}")
    if recon.get("fake_green_count", 0) != 0:
        violations.append("对账出现假绿计数")
    if recon.get("releasable_overlap_keys"):
        violations.append(f"可放行集合互盖: {recon.get('releasable_overlap_keys')}")

    report = {
        "race_key": RACE_KEY,
        "bone_signature": BONE_SIGNATURE,
        "round": round_idx,
        "pairs": pairs,
        "run_id": run_id,
        "pair_records": pair_records,
        "counts": {"formal": formal_n, "shadow_blocked": shadow_n, "pairs": len(pair_records)},
        "reconcile": {
            "run_key": recon.get("run_key"),
            "ok": recon.get("ok"),
            "result": recon.get("result"),
            "formal_count": recon.get("formal_count"),
            "shadow_count": recon.get("shadow_count"),
            "fake_green_count": recon.get("fake_green_count"),
            "overlap_fingerprints": recon.get("overlap_fingerprints"),
            "releasable_overlap_keys": recon.get("releasable_overlap_keys"),
        },
        "formal_set_size": len(formal_body.get("items") or []),
        "shadow_set_size": len(shadow_body.get("items") or []),
        "violations": violations,
        "invariant_pass": not violations,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"race_dd_close_grade_06_round_{round_idx}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="race_dd_close_grade_06 双席并发脚本")
    parser.add_argument("--base-url", default="http://127.0.0.1:12925")
    parser.add_argument("--username", default="dispatcher")
    parser.add_argument("--password", default="drydock")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--pairs", type=int, default=6)
    args = parser.parse_args()

    run_id = uuid.uuid4().hex[:8]
    print(f"[{RACE_KEY}] bone={BONE_SIGNATURE} base={args.base_url} rounds={args.rounds} pairs={args.pairs} run={run_id}")
    try:
        cookie = login(args.base_url, args.username, args.password)
    except Exception as exc:  # noqa: BLE001
        print(f"LOGIN_FAILED: {type(exc).__name__}: {exc}")
        return 2
    print(f"login ok as {args.username}（双席共用写会话）")

    rounds_reports = []
    all_pass = True
    for r in range(1, args.rounds + 1):
        report = run_round(args.base_url, cookie, run_id, r, args.pairs)
        rounds_reports.append(report)
        c = report["counts"]
        print(f"-- 第 {r} 轮：{c['pairs']} 对 | formal={c['formal']} shadow-blocked={c['shadow_blocked']} "
              f"| 对账={report['reconcile']['result']} ok={report['reconcile']['ok']} "
              f"| 不变量={'PASS' if report['invariant_pass'] else 'FAIL'}")
        for p in report["pair_records"]:
            g = p.get("grade") or {}
            print(f"   R{r}P{p['pair']:02d} wo={p['wo_no']} close={((p.get('close') or {}).get('http_status'))} "
                  f"grade={g.get('http_status')}/{g.get('edge')} light={g.get('light') or g.get('closure_state')}")
        if report["violations"]:
            all_pass = False
            for v in report["violations"]:
                print(f"   VIOLATION: {v}")

    aggregate = {
        "race_key": RACE_KEY,
        "bone_signature": BONE_SIGNATURE,
        "run_id": run_id,
        "base_url": args.base_url,
        "rounds": args.rounds,
        "pairs_per_round": args.pairs,
        "all_invariant_pass": all_pass,
        "rounds": [
            {"round": r["round"], "invariant_pass": r["invariant_pass"], "counts": r["counts"],
             "reconcile_result": r["reconcile"]["result"], "violations": r["violations"]}
            for r in rounds_reports
        ],
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "race_dd_close_grade_06.json").write_text(
        json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[{RACE_KEY}] 汇总 all_invariant_pass={all_pass} -> reports/race_dd_close_grade_06.json")
    print(f"骨签 {BONE_SIGNATURE}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
