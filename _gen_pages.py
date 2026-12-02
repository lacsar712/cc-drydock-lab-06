from pathlib import Path

ROOT = Path(__file__).parent / "frontend"
pages = [
    ("ships.html", "船名册", "/ships", "ships.js", "登记在坞船舶与坞修状态"),
    ("dock_intake.html", "进坞申请", "/dock-intake", "dock_intake.js", "排坞与进坞进度"),
    ("hull_thickness.html", "船体测厚", "/hull-thickness", "hull_thickness.js", "板厚读数与告警"),
    ("defect_grading.html", "缺陷分级", "/defect-grading", "defect_grading.js", "船体缺陷 A-D 分级"),
    ("repair_orders.html", "修复工单", "/repair-orders", "repair_orders.js", "缺陷闭环工单"),
    ("seaworth_cert.html", "适航放行证", "/seaworth-cert", "seaworth_cert.js", "草案与正式证作废规则"),
    ("detention_vault.html", "扣留匣", "/detention-vault", "detention_vault.js", "证书与报告扣留"),
    ("exit_survey.html", "出坞贯验", "/exit-survey", "exit_survey.js", "出坞门禁贯验"),
]
tpl = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>坞检台 · {title}</title>
  <link rel="stylesheet" href="/static/css/drydock.css" />
</head>
<body class="app-shell">
  <aside id="rail-nav" class="rail steel-blue"></aside>
  <div class="main-col">
    <header class="top-bar">
      <h1>{title}</h1>
      <p class="page-desc">{desc}</p>
      <p id="session-banner" class="session-banner">加载会话…</p>
    </header>
    <div id="flash-bar" class="flash-bar hidden"></div>
    <section class="panel">
      <h2>当前数据</h2>
      <div id="data-table" class="table-host"></div>
    </section>
    <section class="panel">
      <h2>业务操作</h2>
      <form id="action-form" class="action-form" data-write-only>
        <div id="form-fields"></div>
        <button type="submit" data-write-only>提交</button>
      </form>
    </section>
    <section class="panel panel-secondary">
      <h2>链路说明</h2>
      <p class="chain-note">主链：船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证 → 扣留匣 → 出坞贯验</p>
      <p class="chain-note">本页路径：<code>{path}</code></p>
    </section>
  </div>
  <script src="/static/js/common.js"></script>
  <script src="/static/js/pages/{js}"></script>
</body>
</html>
"""
for fname, title, path, js, desc in pages:
    (ROOT / fname).write_text(
        tpl.format(title=title, desc=desc, path=path, js=js),
        encoding="utf-8",
    )
print("ok", len(pages))