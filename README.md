# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测

## drydock-06 · 工单未闭环禁降级闸

**骨签**：`drydock-06-工单未闭环禁降级闸`　**夹具键**：`工单未闭环却降级放行`
（远航十八 / IMO 9456677 / 缺陷 `DEF-YH18-DD06` / 工单 `WO-YH18-DD06` / 闸键
`DD06-CLOSURE-DEP:WO-YH18-DD06`，种子预置为施工中、`closed_at` 空、快照红灯）。

### 工程形态（分区 + 分岔 + 互斥）

- **主能力 = 降级写口 + 未完旁影分岔**：`backend/services/dd06_gate.py` 是唯一闸口；
  `defect_triage.downgrade_defect` 与路由 `POST /api/dd06/downgrade`（含
  `POST /api/defects/{id}/downgrade` 别名）全部经过它。
- **闭环依赖闸键交坞检快照表拒回刷**：`dd06_closure_snapshots` 记录三态灯
  `green/red/grey`（灰灯=依赖缺失，fail-closed，图标灰亮不算过关）；关单
  `repair_ticket.close_work_order` 在同一 `BEGIN IMMEDIATE` 事务内回刷快照为绿灯；
  未闭环降级每次拒入累计 `reject_refresh_count`。
- **现行正式读口改读「可降级正式集合」** `dd06_formal_downgrades`（指纹 `FP-FORMAL-`，
  必带 `closure_state=已闭环` 与闭环证据）。
- **未闭环偷降影交适航旁路账册双写两轨**：`seaworth_cert.insert_bypass_tracks` 在闸事务内
  同写 `dd06_bypass_ledger`（track=适航旁路账册，releasable=0，verdict=拦截-工单未闭环）
  与 `dd06_bypass_fingerprints`（集名「旁路降级指纹集」，`FP-SHADOW-`），同成同败。
- **总览改读旁路降级指纹集（trusted）**；`reconcile_shadow_06`（`影子对账-06`）联查
  两集指纹交集、假绿闸键、可放行互盖、双轨配对，落 `dd06_reconcile_runs`；
  正常 `ok=true/互斥一致`，故障注入假绿时 `ok=false/假绿异常`。
- **结果集互斥**；闭环取舍落定后分级页只走被选边。灯栏 `[data-dd06-light]`、
  依赖字段栏、降级写口栏 `[data-dd06-downgrade]` 在前端三列隔离
  （`frontend/js/dd06.js` + `frontend/css/drydock.css` 的 `.dd06-*`），
  五页（缺陷分级→修复工单→船体测厚→适航放行证→出坞贯验）均挂 `dd06.js` 切口面板。
- `hull_thickness` 是单测点服务，**不参与闸口**（有源码与测试断言，禁止单点救齐三红）。

### 红→绿证据与测试

```bash
# 先红（基线复现）：reports/dd06_fixture_repro_red.log = REPRO_RED
python3 scripts/dd06_repro_fixture_06.py            # 实现后输出 REPRO_GREEN_BLOCKED

# 三条失败测（先红日志 reports/dd06_red_{a,b,c}.log；绿日志 dd06_green_{a,b,c}.log）
python3 tests/test_dd_f06_a.py   # 甲：未闭环降级不得正式成功
python3 tests/test_dd_f06_b.py   # 乙：对账不得把旁影标假绿
python3 tests/test_dd_f06_c.py   # 丙：Barrier 双席关单×降级同窗不双成

# 双席并发脚本 race_dd_close_grade_06（HTTP，默认 127.0.0.1:12925，3 轮 × 6 对）
python3 scripts/race_dd_close_grade_06.py --rounds 3 --pairs 6

# 收工五页顺序核 06 切口
python3 scripts/dd06_five_pages_check.py

# P6 交表（编号检查 >115，产出 reports/P6_dd06_交表.md / .json；三轮均 328/328）
python3 scripts/dd06_acceptance_table.py

# 闭环灯栏 vs 降级写口栏「灯钮分栏」录屏 + 24 项真实浏览器 DOM 断言
# （Playwright 仅装在 /tmp/dd06venv，Chrome for Testing 解包 /tmp/chrome，
#   依赖库在 /tmp/pwlibs、中文字体配置 /tmp/pwfonts；绿跑末行 RECORD_RESULT PASS assertions=24）
LD_LIBRARY_PATH=/tmp/pwlibs/usr/lib/x86_64-linux-gnu:/tmp/pwlibs/lib/x86_64-linux-gnu \
FONTCONFIG_FILE=/tmp/pwfonts/fonts.conf DD06_CHROME_EXE=/tmp/chrome/chrome-linux64/chrome \
/tmp/dd06venv/bin/python scripts/dd06_record_screen_06.py
```

录屏证据（`reports/`）：`dd06_screen_06_灯钮分栏与闭环被选边.webm`（及 ASCII 副本
`dd06_screen_06_columns.webm`，1440×960 VP9）、关键帧 `dd06_shot_00..07.png`
（`_01` 初始红灯+启用降级钮分栏、`_02` WO_NOT_CLOSED 拦截+FP-SHADOW、`_04` 关单回刷绿灯、
`_05` 正式边 FP-FORMAL+「已走正式边」、`_06` 账册/指纹双轨、`_07` 五页顺序全 ✓）、
`dd06_record_screen_06.json`（24/24 `ok=true`）与 `dd06_record_screen_06_run4_console.log`。
行选择器为 `tr[data-dd06-card="<wo_no>"]`（dd06.js 写入）。

### 本地起服务（任务端口 12925）

```bash
python3 -m venv /tmp/dd06venv && /tmp/dd06venv/bin/pip install -r backend/requirements.txt pytest
DRYDOCK_DATA=/tmp/dd06-run-data DRYDOCK_FRONTEND=/workspace/frontend \
  PYTHONPATH=/workspace/backend \
  /tmp/dd06venv/bin/uvicorn main:app --host 127.0.0.1 --port 12925 --app-dir backend
```

Docker 形态仍为 `docker compose up -d --build`，宿主 **12925** → 容器 12920。
