#!/usr/bin/env python3
"""dd06_record_screen_06 —— 闭环灯与降级钮分栏 录屏 + 关键帧 + DOM 断言。

用 Playwright(Chromium) 走真实浏览器 UI 完成任务卡要求的录屏证据链：
  1. dispatcher UI 登录；
  2. 缺陷分级页：核验表头「闭环灯栏」「降级写口栏」分列、远航十八夹具卡红灯、
     [data-dd06-light="red"] 与 [data-dd06-downgrade] 同卡不同栏；
  3. 点夹具卡「降级放行」→ 409 WO_NOT_CLOSED 内联拦截结果 + FP-SHADOW 旁影；
  4. 修复工单页：点夹具卡「闭环关单」→ 同事务回刷，灯转 green；
  5. 回缺陷分级页：灯绿后再点降级 → 201 formal，页面只走被选正式边
     （正式边标签 + 指纹 + 按钮变「已走正式边」）；
  6. 适航放行证页账册/对账、出坞贯验页五页顺序自检。

产物：
  reports/dd06_screen_recording/*.webm        全程录屏（随后重命名规范名）
  reports/dd06_shot_0*.png                     关键帧截图
  reports/dd06_record_screen_06.json/.log      DOM 断言与事件记录

运行（需先准备好 /tmp/pwlibs 本地库与中文字体，见任务环境；
Chrome for Testing 解包在 /tmp/chrome/chrome-linux64/chrome，
Playwright ffmpeg 缓存于 ~/.cache/ms-playwright/ffmpeg-1013）：

  # 服务须先在 127.0.0.1:12925 起好（建议用全新 DRYDOCK_DATA 以复现 canonical 红→绿弧）
  LD_LIBRARY_PATH=/tmp/pwlibs/usr/lib/x86_64-linux-gnu:/tmp/pwlibs/lib/x86_64-linux-gnu \
  FONTCONFIG_FILE=/tmp/pwfonts/fonts.conf \
  DD06_CHROME_EXE=/tmp/chrome/chrome-linux64/chrome \
  /tmp/dd06venv/bin/python scripts/dd06_record_screen_06.py

成功标志：stdout 末行 `RECORD_RESULT PASS assertions=24`、进程退出码 0，
reports/dd06_record_screen_06.json 中 all_dom_assertions_pass=true、24/24 ok。
注意：行选择器是 tr[data-dd06-card="<wo_no>"]（dd06.js 写入属性），不是 data-dd06。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
VID_DIR = REPORTS / "dd06_screen_recording"
VID_DIR.mkdir(parents=True, exist_ok=True)

BASE = "http://127.0.0.1:12925"
BONE = "drydock-06-工单未闭环禁降级闸"
FIXTURE_WO = "WO-YH18-DD06"

events: list[str] = []
assertions: list[dict] = []


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    events.append(line)


def assert_dom(name: str, ok: bool, evidence: str = "") -> bool:
    assertions.append({"name": name, "ok": bool(ok), "evidence": str(evidence)[:300]})
    log(f"ASSERT {'PASS' if ok else 'FAIL'} :: {name} :: {evidence[:160]}")
    return bool(ok)


# 轮询谓词一律写成「可直接被 page.evaluate 求值的布尔 JS 表达式」（IIFE 亦可），
# 不依赖 wait_for_function 的 raf 轮询，便于在录屏上下文中稳定观测状态落定。
# 注意：dd06.js 渲染行时写入的是 tr[data-dd06-card="<wo_no>"]（见 dd06.js setAttribute），
# 与 fixture_row() 的 locator 选择器保持一致；切勿写成 tr[data-dd06=...]（该属性不存在）。
PRED_FIX = 'WO-YH18-DD06'
PRED_BLOCKED = """(function(){
  var r = document.querySelector('tr[data-dd06-card="WO-YH18-DD06"] .dd06-inline-result.err');
  return !!(r && r.textContent.indexOf('WO_NOT_CLOSED') >= 0);
})()"""
PRED_GREEN = """!!document.querySelector(
  'tr[data-dd06-card="WO-YH18-DD06"] [data-dd06-light="green"]')"""
PRED_FORMAL = """(function(){
  var r = document.querySelector('tr[data-dd06-card="WO-YH18-DD06"] .dd06-inline-result.ok');
  return !!(r && r.textContent.indexOf('正式降级成立') >= 0);
})()"""
PRED_FIVE_PAGES = """document.querySelectorAll(
  '[data-dd06-exit-cut] tr[data-dd06-page-ok="1"]').length === 5"""


def wait_dom(page, expr: str, timeout_ms: int = 20000, label: str = "",
             interval_s: float = 0.4) -> bool:
    """以固定间隔 evaluate 布尔谓词，直到真或超时；返回是否观测到。"""
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    polls = 0
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
        except Exception as exc:  # 页面切换瞬间的执行上下文异常可重试
            last = f"eval-error: {type(exc).__name__}: {str(exc)[:120]}"
        polls += 1
        if last is True:
            log(f"WAIT-OK [{label}] polls={polls}")
            return True
        time.sleep(interval_s)
    log(f"WAIT-TIMEOUT [{label}] polls={polls} last={str(last)[:160]}")
    return False


def take_shot(page, name: str, full_page: bool = True, tries: int = 4) -> bool:
    """截图带重试：headless 合成器偶发 captureScreenshot 失败时退避重试，且绝不抛出。"""
    path = REPORTS / name
    for i in range(tries):
        try:
            page.screenshot(path=str(path), full_page=full_page)
            log(f"截图保存 {name}（{path.stat().st_size} bytes，try={i + 1}）")
            return True
        except Exception as exc:  # 瞬时协议/合成器错误可恢复
            log(f"截图重试 {name} try={i + 1}: {type(exc).__name__} {str(exc)[:140]}")
            time.sleep(0.8 * (i + 1))
    return False


def fixture_row(page):
    return page.locator(f'tr[data-dd06-card="{FIXTURE_WO}"]').first


def main() -> int:
    all_ok = True
    fatal = None
    video_src = None
    # 清掉上一次运行的关键帧与临时录屏，保证本轮产物自洽
    for old in REPORTS.glob("dd06_shot_*.png"):
        try:
            old.unlink()
        except OSError:
            pass
    if VID_DIR.exists():
        for old in VID_DIR.glob("*.webm"):
            try:
                old.unlink()
            except OSError:
                pass
    with sync_playwright() as p:
        launch_kwargs = dict(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
                  "--force-color-profile=srgb", "--lang=zh-CN"],
        )
        chrome_exe = os.environ.get("DD06_CHROME_EXE", "").strip()
        if chrome_exe and Path(chrome_exe).exists():
            launch_kwargs["executable_path"] = chrome_exe
            log(f"使用本地 provisioned Chromium：{chrome_exe}")
        browser = p.chromium.launch(**launch_kwargs)
        context = browser.new_context(
            viewport={"width": 1440, "height": 960},
            locale="zh-CN",
            record_video_dir=str(VID_DIR),
            record_video_size={"width": 1440, "height": 960},
        )
        page = context.new_page()
        if page.video:
            try:
                video_src = str(page.video.path())
            except Exception:
                video_src = None
        page.on("console", lambda m: events.append(f"console.{m.type}: {m.text[:200]}")
                if m.type == "error" else None)
        page.on("pageerror", lambda e: events.append(f"pageerror: {e}"))

        try:
            # ---- 0. 登录 ----
            page.goto(BASE + "/login", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(600)
            take_shot(page, "dd06_shot_00_login.png")
            page.fill('input[name="username"]', "dispatcher")
            page.fill('input[name="password"]', "drydock")
            page.click('button[type="submit"]')
            page.wait_for_url("**/ships**", timeout=15000)
            log("UI 登录成功，落地 /ships")
            assert_dom("登录后导航到船名册", "/ships" in page.url, page.url)

            # ---- 1. 缺陷分级页：灯/钮分栏 ----
            page.goto(BASE + "/defect-grading", wait_until="networkidle", timeout=30000)
            page.wait_for_selector("[data-dd06-grade-cards] table.dd06-table", timeout=20000)
            row = fixture_row(page)
            row.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(800)  # 等集合/对账渲染
            headers = [th.inner_text().strip() for th in
                       page.locator("[data-dd06-grade-cards] thead th").all()]
            log(f"分级卡表头：{headers}")
            all_ok &= assert_dom("分级页表头含「闭环灯栏」列", any("闭环灯栏" in h for h in headers), headers)
            all_ok &= assert_dom("分级页表头含「降级写口栏」列（灯钮分栏）",
                                 any("降级写口栏" in h for h in headers), headers)
            light_attr = row.locator("[data-dd06-light]").first.get_attribute("data-dd06-light")
            light_label = row.locator(".dd06-light-text").first.inner_text().strip()
            has_dg_btn = row.locator("[data-dd06-downgrade]").count() == 1
            # 灯与钮位于不同 td（分栏）
            light_td = row.locator("td.dd06-light-cell")
            action_td = row.locator("td.dd06-col-action")
            separate = light_td.count() == 1 and action_td.count() == 1 and \
                light_td.first.evaluate("el => el.cellIndex") != action_td.first.evaluate("el => el.cellIndex")
            bone_visible = page.locator("[data-dd06-bone]").first.is_visible()
            bone_text = page.locator("[data-dd06-bone]").first.inner_text().strip()
            take_shot(page, "dd06_shot_01_grade_red_columns.png")
            all_ok &= assert_dom("夹具卡初始灯态 red（未闭环）", light_attr == "red",
                                 f"attr={light_attr} label={light_label}")
            all_ok &= assert_dom("夹具卡同一行存在独立降级写钮", has_dg_btn)
            all_ok &= assert_dom("灯栏与钮栏是不同表格列（分栏隔离）", separate,
                                 f"light_cell={light_td.first.evaluate('el=>el.cellIndex')} "
                                 f"action={action_td.first.evaluate('el=>el.cellIndex')}")
            all_ok &= assert_dom("骨签在分级页可见且字面量正确", bone_visible and BONE in bone_text, bone_text)
            recon_text_1 = page.locator("[data-dd06-recon] .dd06-recon").first.inner_text()
            all_ok &= assert_dom("分级页对账条可见且互斥一致", "互斥一致" in recon_text_1, recon_text_1[:200])

            # ---- 2. 点降级：未闭环必须被拦，出 WO_NOT_CLOSED + 旁影指纹 ----
            row = fixture_row(page)
            row.locator("[data-dd06-downgrade]").click()
            blocked_seen = wait_dom(page, PRED_BLOCKED, 20000, "降级拦截 WO_NOT_CLOSED")
            page.wait_for_timeout(1200)
            row = fixture_row(page)
            result_err = row.locator(".dd06-inline-result.err").first.inner_text().strip() \
                if row.locator(".dd06-inline-result.err").count() else ""
            shadow_tag = row.locator(".dd06-tag-shadow").first.inner_text().strip() \
                if row.locator(".dd06-tag-shadow").count() else ""
            take_shot(page, "dd06_shot_02_grade_blocked_shadow.png")
            all_ok &= assert_dom("点击降级后 UI 显示 WO_NOT_CLOSED 拦截结果", blocked_seen, result_err)
            all_ok &= assert_dom("拦截结果携带 FP-SHADOW 旁影指纹", "FP-SHADOW-" in result_err, result_err)
            all_ok &= assert_dom("卡片所选边显示旁影分岔标签", "旁影" in shadow_tag, shadow_tag)
            log(f"拦截内联结果：{result_err[:220]}")

            # ---- 3. 修复工单页：关单 → 快照回刷绿灯 ----
            page.goto(BASE + "/repair-orders", wait_until="networkidle", timeout=30000)
            page.wait_for_selector("[data-dd06-wo-cards] table.dd06-table", timeout=20000)
            row = fixture_row(page)
            row.wait_for(state="visible", timeout=10000)
            wo_headers = [th.inner_text().strip() for th in
                          page.locator("[data-dd06-wo-cards] thead th").all()]
            all_ok &= assert_dom("工单页表头含「闭环灯栏」与「闭环操作栏」",
                                 any("闭环灯栏" in h for h in wo_headers) and
                                 any("闭环操作栏" in h for h in wo_headers), wo_headers)
            before_light = fixture_row(page).locator("[data-dd06-light]").first.get_attribute("data-dd06-light")
            all_ok &= assert_dom("工单页关单前夹具卡红灯", before_light == "red", before_light)
            take_shot(page, "dd06_shot_03_wo_before_close_red.png")
            fixture_row(page).locator("[data-dd06-close]").click()
            green_seen = wait_dom(page, PRED_GREEN, 20000, "关单回刷后灯转 green")
            page.wait_for_timeout(1000)
            row = fixture_row(page)
            after_light = row.locator("[data-dd06-light]").first.get_attribute("data-dd06-light")
            close_btn_text = row.locator("[data-dd06-close]").first.inner_text().strip()
            close_disabled = row.locator("[data-dd06-close]").first.is_disabled()
            close_result = row.locator(".dd06-inline-result.ok").first.inner_text().strip() \
                if row.locator(".dd06-inline-result.ok").count() else ""
            take_shot(page, "dd06_shot_04_wo_closed_green.png")
            all_ok &= assert_dom("关单同事务回刷后灯转 green", green_seen and after_light == "green",
                                 f"after={after_light}")
            all_ok &= assert_dom("关单钮变为禁用「已关闭·快照绿灯」", close_disabled and "已关闭" in close_btn_text,
                                 close_btn_text)
            all_ok &= assert_dom("关单内联结果记录快照回刷绿灯", "快照" in close_result and "绿灯" in close_result,
                                 close_result)

            # ---- 4. 回分级页：绿灯后降级 → 只走正式边 ----
            page.goto(BASE + "/defect-grading", wait_until="networkidle", timeout=30000)
            page.wait_for_selector("[data-dd06-grade-cards] table.dd06-table", timeout=20000)
            wait_dom(page, PRED_GREEN, 15000, "回分级页观测绿灯")
            row = fixture_row(page)
            dg_btn = row.locator("[data-dd06-downgrade]")
            btn_disabled_before = dg_btn.is_disabled()
            all_ok &= assert_dom("闭环落定但未走正式边前，降级写口仍可用（只走被选边）",
                                 btn_disabled_before is False, f"disabled={btn_disabled_before}")
            dg_btn.click()
            formal_seen = wait_dom(page, PRED_FORMAL, 20000, "闭环后正式降级成立")
            page.wait_for_timeout(1500)
            row = fixture_row(page)
            formal_tag = row.locator(".dd06-tag-formal").first.inner_text().strip() \
                if row.locator(".dd06-tag-formal").count() else ""
            formal_fp = row.locator(".dd06-fp").first.inner_text().strip() \
                if row.locator(".dd06-fp").count() else ""
            final_btn_text = row.locator("[data-dd06-downgrade]").first.inner_text().strip()
            final_btn_disabled = row.locator("[data-dd06-downgrade]").first.is_disabled()
            formal_result = row.locator(".dd06-inline-result.ok").first.inner_text().strip() \
                if row.locator(".dd06-inline-result.ok").count() else ""
            recon_final = page.locator("[data-dd06-recon] .dd06-recon").first.inner_text()
            take_shot(page, "dd06_shot_05_grade_formal_selected_edge.png")
            all_ok &= assert_dom("闭环后降级 UI 返回「正式降级成立」", formal_seen, formal_result)
            all_ok &= assert_dom("卡片被选边显示正式边标签 + FP-FORMAL 指纹",
                                 "正式边" in formal_tag and formal_fp.startswith("FP-FORMAL-"),
                                 f"tag={formal_tag} fp={formal_fp}")
            all_ok &= assert_dom("降级钮落定后禁用并显示「已走正式边」（分级页只走被选边）",
                                 final_btn_disabled and "正式边" in final_btn_text, final_btn_text)
            all_ok &= assert_dom("最终对账仍互斥一致且假绿闸键为 0",
                                 "互斥一致" in recon_final and "假绿闸键 0 个" in recon_final,
                                 recon_final[:220])

            # ---- 5. 适航页：账册双写 + 对账 ----
            page.goto(BASE + "/seaworth-cert", wait_until="networkidle", timeout=30000)
            page.wait_for_selector("[data-dd06-cert-ledger] table.dd06-table", timeout=20000)
            page.wait_for_timeout(1000)
            ledger_rows = page.locator("[data-dd06-cert-ledger] tbody tr").count()
            recon_cert = page.locator("[data-dd06-recon] .dd06-recon").first.inner_text()
            take_shot(page, "dd06_shot_06_cert_ledger_recon.png")
            all_ok &= assert_dom("适航页旁路账册有双写留痕行", ledger_rows >= 1, f"rows={ledger_rows}")
            all_ok &= assert_dom("适航页对账条互斥一致", "互斥一致" in recon_cert, recon_cert[:200])

            # ---- 6. 出坞页：五页顺序自检表全部回读骨签 ----
            page.goto(BASE + "/exit-survey", wait_until="networkidle", timeout=30000)
            page.wait_for_selector("[data-dd06-exit-cut] table", timeout=20000)
            five_ok = wait_dom(page, PRED_FIVE_PAGES, 40000, "出坞页五页顺序回读全部 ok=1")
            page.wait_for_timeout(500)
            take_shot(page, "dd06_shot_07_exit_five_pages.png")
            marks = [page.locator(f'[data-dd06-page-mark="{p}"]').inner_text()
                     for p in ["/defect-grading", "/repair-orders", "/hull-thickness",
                               "/seaworth-cert", "/exit-survey"]]
            all_ok &= assert_dom("出坞页五页顺序回读全部含骨签+dd06.js", five_ok, json.dumps(marks, ensure_ascii=False))

            video_src = page.video.path() if page.video else video_src
            log(f"录屏临时文件：{video_src}")
            context.close()
        except Exception as exc:  # 任何步骤致命异常都落报告，不吞证据
            fatal = f"{type(exc).__name__}: {exc}"
            log(f"FATAL 流程异常：{fatal}")
            try:
                take_shot(page, "dd06_shot_99_fatal.png")
            except Exception:
                pass
            assert_dom("录屏流程未发生致命异常", False, fatal)
            all_ok = False
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass

    # 规整录屏文件名
    final_video = REPORTS / "dd06_screen_06_灯钮分栏与闭环被选边.webm"
    if video_src and Path(video_src).exists():
        shutil.move(str(video_src), str(final_video))
        # 同时给一个 ASCII 名，便于工具链引用
        ascii_video = REPORTS / "dd06_screen_06_columns.webm"
        shutil.copyfile(str(final_video), str(ascii_video))
        log(f"录屏已保存：{final_video} ({final_video.stat().st_size} bytes)")
    else:
        log("WARN: 未取得录屏文件")

    report = {
        "bone_signature": BONE,
        "base_url": BASE,
        "all_dom_assertions_pass": all_ok,
        "fatal": fatal,
        "assertions": assertions,
        "events": events[-80:],
        "video": str(final_video) if final_video.exists() else None,
        "screenshots": sorted(str(p.name) for p in REPORTS.glob("dd06_shot_0*.png")),
    }
    (REPORTS / "dd06_record_screen_06.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORTS / "dd06_record_screen_06.log").write_text("\n".join(events) + "\n", encoding="utf-8")
    log(f"RECORD_RESULT {'PASS' if all_ok else 'FAIL'} assertions={len(assertions)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
