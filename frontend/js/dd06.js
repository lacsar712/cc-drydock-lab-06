/* =====================================================================
 * drydock-06 工单未闭环禁降级闸 —— 五页共享前端切口
 * 骨签：drydock-06-工单未闭环禁降级闸
 *
 * 分区（任务卡硬约束）：
 *   - 闭环灯栏 [data-dd06-light]：只读坞检快照灯卡（green/red/grey），
 *     灰灯不算过关；
 *   - 降级写口栏 [data-dd06-downgrade]：独立写按钮，POST /api/dd06/downgrade，
 *     与灯栏分栏、与闭环依赖字段隔离；
 *   - 正式集合读 /api/dd06/formal-set（可降级正式集合）；
 *   - 总览指纹读 /api/dd06/shadow-set（旁路降级指纹集，trusted）；
 *   - 对账 /api/dd06/reconcile（影子对账-06）。
 * 纯原生 JS（ES5 风格 + fetch），无外部依赖。
 * ===================================================================== */
(function () {
  "use strict";

  var BONE = "drydock-06-工单未闭环禁降级闸";
  var GRADE_RANK = { A: 0, B: 1, C: 2, D: 3 };
  var RANK_GRADE = ["A", "B", "C", "D"];

  function h(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) {
      node.className = cls;
    }
    if (text !== null && text !== undefined) {
      node.textContent = String(text);
    }
    return node;
  }

  function postJSON(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (res) {
      return res.json().then(function (data) {
        return { status: res.status, data: data || {} };
      }).catch(function () {
        return { status: res.status, data: {} };
      });
    });
  }

  function getJSON(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (res) {
      return res.json().then(function (data) {
        return { status: res.status, data: data || {} };
      });
    });
  }

  function flash(msg, isErr) {
    if (window.DrydockUI && typeof window.DrydockUI.flash === "function") {
      window.DrydockUI.flash(msg, !!isErr);
      return;
    }
    var bar = document.getElementById("flash-bar");
    if (bar) {
      bar.textContent = msg;
      bar.className = "flash-bar " + (isErr ? "flash-err" : "flash-ok");
      bar.classList.remove("hidden");
    }
  }

  var lastResults = {};
  var readOnly = false;
  var boardCache = null;

  /* ---------------- 灯栏（只读侧） ---------------- */

  function lightCell(card) {
    var td = h("td", "dd06-light-cell");
    var dot = h("span", "closure-light light-" + card.light);
    dot.setAttribute("data-dd06-light", card.light);
    dot.setAttribute("title", card.light_label || card.light);
    td.appendChild(dot);
    var label = h("span", "dd06-light-text t-" + card.light, card.light_label || card.light);
    td.appendChild(label);
    var sub = h("div", "dd06-dep-sub",
      "工单状态：" + (card.wo_status || "—") + "｜closed_at：" + (card.closed_at || "空"));
    td.appendChild(sub);
    return td;
  }

  function depFieldCell(card) {
    var td = h("td", "dd06-col-field");
    var field = h("div", "dd06-dep-field", card.gate_key || "（无闸键）");
    field.setAttribute("data-dd06-closure-field", "gate_key");
    td.appendChild(field);
    td.appendChild(h("span", "dd06-dep-sub", card.closure_field_desc || "闭环依赖字段：status=已关闭 且 closed_at 非空"));
    var snap = card.snapshot || {};
    td.appendChild(h("span", "dd06-dep-sub",
      "坞检快照表 dd06_closure_snapshots：回刷 " + (snap.refresh_count || 0) +
      " 次｜拒回刷 " + (snap.reject_refresh_count || 0) + " 次｜源 " +
      (snap.snapshot_source || "dock-inspection-snapshot")));
    return td;
  }

  function edgeCell(card) {
    var td = h("td");
    if (card.edge_state === "formal" && card.formal) {
      td.appendChild(h("span", "dd06-tag dd06-tag-formal", "正式边 · 可降级正式集合"));
      td.appendChild(h("div", "dd06-fp", card.formal.fingerprint || ""));
      td.appendChild(h("div", "dd06-dep-sub", "闭环证据：" + (card.formal.closed_evidence || "")));
    } else if (card.edge_state === "shadow-blocked") {
      td.appendChild(h("span", "dd06-tag dd06-tag-shadow", "旁影分岔 ×" + card.shadow_count + "（旁路指纹集）"));
      td.appendChild(h("div", "dd06-dep-sub", "未闭环偷降只入适航旁路账册，不放行"));
    } else {
      td.appendChild(h("span", "dd06-tag dd06-tag-clean", "无降级尝试"));
    }
    var lr = lastResults[String(card.wo_id)];
    if (lr) {
      td.appendChild(h("div", "dd06-inline-result " + (lr.kind === "ok" ? "ok" : "err"), lr.text));
    }
    return td;
  }

  function baseInfoCell(card) {
    var td = h("td");
    td.appendChild(h("div", "dd06-dep-field", card.wo_no || ("WO#" + card.wo_id)));
    td.appendChild(h("div", "dd06-dep-sub",
      (card.ship_name || ("ship#" + card.ship_id)) +
      (card.imo_code ? "（IMO " + card.imo_code + "）" : "")));
    td.appendChild(h("div", "dd06-dep-sub",
      "缺陷：" + (card.defect_code || "—") + "｜现行级 " + (card.defect_grade || "—")));
    return td;
  }

  /* ---------------- 写口栏（与灯栏分栏） ---------------- */

  function gradeActionCell(card) {
    var td = h("td", "dd06-col-action");
    var box = h("div", "dd06-action-cell");

    var sel = h("select", "dd06-to-grade");
    sel.setAttribute("aria-label", "目标降级等级");
    ["A", "B", "C", "D"].forEach(function (g) {
      var opt = h("option", null, g);
      opt.value = g;
      sel.appendChild(opt);
    });
    var fromRank = GRADE_RANK[card.defect_grade] != null ? GRADE_RANK[card.defect_grade] : 1;
    var defaultTo = RANK_GRADE[Math.min(3, fromRank + 1)] || "C";
    sel.value = defaultTo;
    if (readOnly) {
      sel.disabled = true;
    }
    box.appendChild(sel);

    var btn = h("button", "dd06-btn dd06-downgrade-btn", "降级放行");
    btn.type = "button";
    btn.setAttribute("data-dd06-downgrade", "1");
    btn.setAttribute("data-wo-id", String(card.wo_id));
    btn.setAttribute("data-ship-id", String(card.ship_id || 2));
    btn.setAttribute("data-from-grade", card.defect_grade || "B");
    btn.setAttribute("data-write-only", "1");
    if (readOnly) {
      btn.disabled = true;
      btn.title = "观察账号只读";
    }
    if (card.is_closed && card.formal) {
      btn.disabled = true;
      btn.className = "dd06-btn dd06-btn-done";
      btn.textContent = "已走正式边";
    }
    box.appendChild(btn);

    var result = h("div", "dd06-inline-result");
    result.setAttribute("data-dd06-result", String(card.wo_id));
    var lr = lastResults[String(card.wo_id)];
    if (lr) {
      result.className = "dd06-inline-result " + (lr.kind === "ok" ? "ok" : "err");
      result.textContent = lr.text;
    }
    box.appendChild(result);
    td.appendChild(box);
    return td;
  }

  function woActionCell(card) {
    var td = h("td", "dd06-col-action");
    var box = h("div", "dd06-action-cell");
    var btn = h("button", "dd06-btn dd06-close-btn", "闭环关单");
    btn.type = "button";
    btn.setAttribute("data-dd06-close", "1");
    btn.setAttribute("data-wo-id", String(card.wo_id));
    btn.setAttribute("data-write-only", "1");
    if (readOnly) {
      btn.disabled = true;
      btn.title = "观察账号只读";
    }
    if (card.is_closed) {
      btn.disabled = true;
      btn.className = "dd06-btn dd06-btn-done";
      btn.textContent = "已关闭·快照绿灯";
    }
    box.appendChild(btn);
    var link = h("a", "dd06-section-note", "到缺陷分级页走降级写口 →");
    link.href = "/defect-grading";
    link.style.display = "block";
    link.style.marginTop = "0.35rem";
    box.appendChild(link);
    var result = h("div", "dd06-inline-result");
    result.setAttribute("data-dd06-result", String(card.wo_id));
    var lr = lastResults[String(card.wo_id)];
    if (lr) {
      result.className = "dd06-inline-result " + (lr.kind === "ok" ? "ok" : "err");
      result.textContent = lr.text;
    }
    box.appendChild(result);
    td.appendChild(box);
    return td;
  }

  function renderCards(host, cards, mode) {
    if (!host) {
      return;
    }
    host.innerHTML = "";
    if (!cards || !cards.length) {
      host.appendChild(h("div", "dd06-empty", "暂无闭环依赖工单卡。"));
      return;
    }
    var table = h("table", "dd06-table");
    var thead = h("thead");
    var hr = h("tr");
    var headers = mode === "grade"
      ? [
          ["工单 / 缺陷", ""],
          ["闭环灯栏（只读·灰灯不算过关）", "dd06-col-light"],
          ["闭环依赖字段 / 闸键（隔离）", "dd06-col-field"],
          ["降级写口栏（独立写口·与灯栏分栏）", "dd06-col-action"],
          ["闭环取舍后被选边", ""],
        ]
      : [
          ["工单 / 缺陷", ""],
          ["闭环灯栏（只读·灰灯不算过关）", "dd06-col-light"],
          ["闭环依赖字段 / 闸键（隔离）", "dd06-col-field"],
          ["闭环操作栏（关单同事务回刷快照）", "dd06-col-action"],
          ["闭环取舍后被选边", ""],
        ];
    headers.forEach(function (pair) {
      var th = h("th", pair[1], pair[0]);
      if (pair[0].indexOf("闭环灯栏") === 0) {
        th.setAttribute("data-dd06-col", "light");
      }
      if (pair[0].indexOf("降级写口栏") === 0) {
        th.setAttribute("data-dd06-col", "downgrade");
      }
      if (pair[0].indexOf("闭环操作栏") === 0) {
        th.setAttribute("data-dd06-col", "close");
      }
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);

    var tbody = h("tbody");
    cards.forEach(function (card) {
      var tr = h("tr");
      tr.setAttribute("data-dd06-card", card.wo_no || String(card.wo_id));
      tr.appendChild(baseInfoCell(card));
      tr.appendChild(lightCell(card));
      tr.appendChild(depFieldCell(card));
      tr.appendChild(mode === "grade" ? gradeActionCell(card) : woActionCell(card));
      tr.appendChild(edgeCell(card));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.appendChild(table);
  }

  /* ---------------- 集合 / 账册 / 对账 ---------------- */

  function renderRecon(rec) {
    if (!rec) {
      return;
    }
    var hosts = document.querySelectorAll("[data-dd06-recon]");
    Array.prototype.forEach.call(hosts, function (host) {
      host.innerHTML = "";
      var box = h("div", "dd06-recon " + (rec.ok ? "dd06-recon-ok" : "dd06-recon-err"));
      box.setAttribute("data-dd06-recon-ok", rec.ok ? "1" : "0");
      box.appendChild(h("div", null,
        "影子对账-06（run_key=" + rec.run_key + "）｜结果：" + rec.result +
        "｜ok=" + rec.ok + "｜运行#" + rec.run_id));
      box.appendChild(h("div", "dd06-recon-key",
        "正式集合 " + rec.formal_count + " 行 ｜ 旁路指纹 " + rec.shadow_count + " 轨 ｜ 假绿闸键 " +
        rec.fake_green_count + " 个 ｜ 指纹交集 " + JSON.stringify(rec.overlap_fingerprints || []) +
        " ｜ 可放行互盖 " + JSON.stringify(rec.releasable_overlap_keys || []) +
        " ｜ 账册/指纹双轨缺配 " + rec.track_pair_missing));
      if (!rec.ok && rec.fake_green_keys && rec.fake_green_keys.length) {
        box.appendChild(h("div", null, "假绿异常键：" + rec.fake_green_keys.join("、")));
      }
      host.appendChild(box);
    });
  }

  function renderFormalSet(host, items) {
    if (!host) {
      return;
    }
    host.innerHTML = "";
    if (!items || !items.length) {
      host.appendChild(h("div", "dd06-empty",
        "可降级正式集合暂无记录：工单未闭环的降级一律被闸口拒绝，不得进入本集。"));
      return;
    }
    var table = h("table", "dd06-table");
    var hr = h("tr");
    ["降级单号", "闸键", "工单", "缺陷", "转换", "正式指纹", "闭环证据", "时间"].forEach(function (t) {
      hr.appendChild(h("th", null, t));
    });
    table.appendChild(h("thead")).appendChild(hr);
    var tbody = h("tbody");
    items.forEach(function (r) {
      var tr = h("tr");
      tr.appendChild(h("td", "dd06-dep-field", r.downgrade_no));
      tr.appendChild(h("td", "dd06-dep-field", r.gate_key));
      tr.appendChild(h("td", null, r.wo_no || ("#" + r.wo_id)));
      tr.appendChild(h("td", null, r.defect_code || "—"));
      tr.appendChild(h("td", null, r.transition));
      var fpTd = h("td");
      fpTd.appendChild(h("span", "dd06-fp", r.fingerprint));
      tr.appendChild(fpTd);
      tr.appendChild(h("td", "dd06-section-note", r.closed_evidence || ""));
      tr.appendChild(h("td", null, r.created_at || ""));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.appendChild(table);
  }

  function renderShadowSet(host, items) {
    if (!host) {
      return;
    }
    host.innerHTML = "";
    if (!items || !items.length) {
      host.appendChild(h("div", "dd06-empty",
        "旁路降级指纹集暂无 trusted 指纹（未闭环偷降被拦后会在此留 FP-SHADOW- 指纹）。"));
      return;
    }
    var table = h("table", "dd06-table");
    var hr = h("tr");
    ["旁路指纹", "闸键", "工单", "缺陷", "转换", "账册号", "账册判定", "时间"].forEach(function (t) {
      hr.appendChild(h("th", null, t));
    });
    table.appendChild(h("thead")).appendChild(hr);
    var tbody = h("tbody");
    items.forEach(function (r) {
      var tr = h("tr");
      var fpTd = h("td");
      fpTd.appendChild(h("span", "dd06-fp", r.fingerprint));
      tr.appendChild(fpTd);
      tr.appendChild(h("td", "dd06-dep-field", r.gate_key));
      tr.appendChild(h("td", null, r.wo_no || "—"));
      tr.appendChild(h("td", null, r.defect_code || "—"));
      tr.appendChild(h("td", null, r.grade_transition));
      tr.appendChild(h("td", "dd06-dep-field", r.ledger_no || ("ledger#" + r.ledger_id)));
      tr.appendChild(h("td", null, r.ledger_verdict || "拦截-工单未闭环"));
      tr.appendChild(h("td", null, r.created_at || ""));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.appendChild(table);
  }

  function renderLedger(host, rows) {
    if (!host) {
      return;
    }
    host.innerHTML = "";
    if (!rows || !rows.length) {
      host.appendChild(h("div", "dd06-empty", "适航旁路账册暂无记录。"));
      return;
    }
    var table = h("table", "dd06-table");
    var hr = h("tr");
    ["账册号", "闸键", "工单", "转换", "轨", "判定", "可放行", "对账", "时间"].forEach(function (t) {
      hr.appendChild(h("th", null, t));
    });
    table.appendChild(h("thead")).appendChild(hr);
    var tbody = h("tbody");
    rows.forEach(function (r) {
      var tr = h("tr");
      tr.appendChild(h("td", "dd06-dep-field", r.ledger_no));
      tr.appendChild(h("td", "dd06-dep-field", r.gate_key));
      tr.appendChild(h("td", null, r.wo_no || "—"));
      tr.appendChild(h("td", null, r.transition));
      tr.appendChild(h("td", null, r.track || "适航旁路账册"));
      tr.appendChild(h("td", null, r.verdict));
      var relTd = h("td");
      if (Number(r.releasable) === 1) {
        relTd.appendChild(h("span", "dd06-tag dd06-tag-fake", "releasable=1 假绿"));
      } else {
        relTd.appendChild(h("span", "dd06-tag dd06-tag-shadow", "releasable=0 拦截"));
      }
      tr.appendChild(relTd);
      tr.appendChild(h("td", null, Number(r.reconciled) === 1 ? "已对账" : "待对账"));
      tr.appendChild(h("td", null, r.created_at || ""));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.appendChild(table);
  }

  function renderCutStatus(board) {
    var nodes = document.querySelectorAll("[data-dd06-cut-status]");
    var text = "骨签 " + board.signature + "｜夹具键「" + board.fixture_key +
      "」｜对账 " + board.reconcile.result + "（假绿 " + board.reconcile.fake_green_count +
      "）｜可降级正式集合 " + board.formal_set.length + " 行｜旁路降级指纹集 " +
      board.shadow_set.length + " 轨｜两集互斥";
    Array.prototype.forEach.call(nodes, function (n) {
      n.textContent = text;
      n.setAttribute("data-dd06-cut-ok", board.reconcile.ok ? "1" : "0");
    });
    var fc = document.querySelector("[data-dd06-formal-count]");
    if (fc) {
      fc.textContent = "正式 " + board.formal_set.length;
    }
    var sc = document.querySelector("[data-dd06-shadow-count]");
    if (sc) {
      sc.textContent = "指纹 " + board.shadow_set.length;
    }
    var bones = document.querySelectorAll("[data-dd06-bone]");
    Array.prototype.forEach.call(bones, function (n) {
      n.textContent = board.signature;
    });
    var hs = document.querySelector("[data-dd06-hull-summary]");
    if (hs) {
      hs.innerHTML = "";
      hs.appendChild(h("div", "dd06-legend",
        "船体测厚（hull_thickness）是单测点读服务，不承载 06 闸口；禁降级闸落在 " +
        "repair_ticket（闭环读/关单回刷）→ defect_triage（降级写口）→ dd06_gate（闸）→ " +
        "seaworth_cert（旁路账册双写/影子对账），hull_thickness 单点禁止救齐三红。"));
      hs.appendChild(h("div", "dd06-section-note", text));
    }
  }

  var FIVE_PAGES = [
    { href: "/defect-grading", label: "缺陷分级" },
    { href: "/repair-orders", label: "修复工单" },
    { href: "/hull-thickness", label: "船体测厚" },
    { href: "/seaworth-cert", label: "适航放行证" },
    { href: "/exit-survey", label: "出坞贯验" },
  ];

  function renderExitCut() {
    var host = document.querySelector("[data-dd06-exit-cut]");
    if (!host) {
      return;
    }
    host.innerHTML = "";
    var table = h("table", "dd06-table");
    var hr = h("tr");
    ["五页链 06 切口顺序", "页面", "骨签标记", "HTTP"].forEach(function (t) {
      hr.appendChild(h("th", null, t));
    });
    table.appendChild(h("thead")).appendChild(hr);
    var tbody = h("tbody");
    host.appendChild(table);
    FIVE_PAGES.forEach(function (p, idx) {
      var tr = h("tr");
      tr.appendChild(h("td", null, "第 " + (idx + 1) + " 站"));
      var tdPage = h("td");
      var a = h("a", null, p.label + " " + p.href);
      a.href = p.href;
      tdPage.appendChild(a);
      tr.appendChild(tdPage);
      var tdMark = h("td", "dd06-section-note", "核验中…");
      tdMark.setAttribute("data-dd06-page-mark", p.href);
      tr.appendChild(tdMark);
      tr.appendChild(h("td", "dd06-section-note", "…"));
      tbody.appendChild(tr);
      table.appendChild(tbody);
      fetch(p.href, { credentials: "same-origin" })
        .then(function (r) { return r.text().then(function (t) { return { status: r.status, text: t }; }); })
        .then(function (res) {
          var hasBone = res.text.indexOf(BONE) >= 0;
          var hasHook = res.text.indexOf("dd06.js") >= 0;
          tdMark.textContent = (hasBone ? "✓ 含骨签" : "✗ 缺骨签") + (hasHook ? "｜✓ 挂 dd06.js" : "｜✗ 缺脚本");
          tdMark.className = "dd06-section-note " + (hasBone && hasHook ? "t-green" : "t-red");
          tr.lastChild.textContent = String(res.status);
          tr.setAttribute("data-dd06-page-ok", (res.status === 200 && hasBone && hasHook) ? "1" : "0");
        })
        .catch(function () {
          tdMark.textContent = "✗ 抓取失败";
          tr.lastChild.textContent = "ERR";
          tr.setAttribute("data-dd06-page-ok", "0");
        });
    });
  }

  /* ---------------- 动作 ---------------- */

  function handleDowngrade(btn) {
    var woId = btn.getAttribute("data-wo-id");
    var shipId = btn.getAttribute("data-ship-id") || "2";
    var fromGrade = btn.getAttribute("data-from-grade") || "B";
    var cardCell = btn.closest ? btn.closest(".dd06-action-cell") : null;
    var sel = cardCell ? cardCell.querySelector(".dd06-to-grade") : null;
    var toGrade = sel ? sel.value : "C";
    var result = cardCell ? cardCell.querySelector(".dd06-inline-result") : null;
    btn.disabled = true;
    btn.classList.remove("is-blocked-attempt");
    if (result) {
      result.className = "dd06-inline-result";
      result.textContent = "降级写口提交中（BEGIN IMMEDIATE 闸事务）…";
    }
    var dgNo = "DG-UI-" + woId + "-" + Date.now().toString(36).toUpperCase();
    postJSON("/api/dd06/downgrade", {
      ship_id: Number(shipId),
      wo_id: Number(woId),
      from_grade: fromGrade,
      to_grade: toGrade,
      downgrade_no: dgNo,
    }).then(function (r) {
      var d = r.data || {};
      if (r.status === 201 && d.ok && d.edge === "formal") {
        lastResults[String(woId)] = {
          kind: "ok",
          text: "正式降级成立：" + (d.item && d.item.downgrade_no) + "｜指纹 " +
            (d.item && d.item.fingerprint) + "｜闭环态 " + (d.item && d.item.closure_state),
        };
        flash("降级成功：闭环已满足，分级页只走被选正式边（" + dgNo + "）", false);
      } else {
        var code = d.code || ("HTTP_" + r.status);
        var fp = d.shadow && d.shadow.fingerprint ? d.shadow.fingerprint : "";
        lastResults[String(woId)] = {
          kind: "err",
          text: "闸口拦截 " + code + "：" + (d.error || "未闭环禁降级") +
            (fp ? "｜旁影双写 " + fp : ""),
        };
        btn.classList.add("is-blocked-attempt");
        flash("工单未闭环禁降级闸拦截：" + code + "（正式集无行，影入旁路账册）", true);
      }
      return loadBoard();
    }).catch(function (e) {
      lastResults[String(woId)] = { kind: "err", text: "请求异常：" + e.message };
      btn.disabled = false;
      if (result) {
        result.className = "dd06-inline-result err";
        result.textContent = "请求异常：" + e.message;
      }
    });
  }

  function handleClose(btn) {
    var woId = btn.getAttribute("data-wo-id");
    var cardCell = btn.closest ? btn.closest(".dd06-action-cell") : null;
    var result = cardCell ? cardCell.querySelector(".dd06-inline-result") : null;
    btn.disabled = true;
    if (result) {
      result.className = "dd06-inline-result";
      result.textContent = "关单席提交中（同事务回刷坞检快照）…";
    }
    postJSON("/api/work-orders/" + woId + "/close", {}).then(function (r) {
      var d = r.data || {};
      if (r.status === 200 && d.ok && d.item) {
        lastResults[String(woId)] = {
          kind: "ok",
          text: "关单成功：status=" + d.item.status + "｜closed_at=" + d.item.closed_at +
            "｜坞检快照同事务回刷绿灯",
        };
        flash("工单 " + woId + " 已关闭，闭环灯转绿、快照拒回刷计数不再增加", false);
      } else {
        lastResults[String(woId)] = { kind: "err", text: "关单失败：" + (d.error || ("HTTP " + r.status)) };
        btn.disabled = false;
        flash("关单失败：" + (d.error || r.status), true);
      }
      return loadBoard();
    }).catch(function (e) {
      lastResults[String(woId)] = { kind: "err", text: "请求异常：" + e.message };
      btn.disabled = false;
      if (result) {
        result.className = "dd06-inline-result err";
        result.textContent = "请求异常：" + e.message;
      }
    });
  }

  function handleReconRefresh(btn) {
    btn.disabled = true;
    getJSON("/api/dd06/reconcile").then(function (r) {
      renderRecon(r.data.item || r.data);
      flash("影子对账-06 已联查：" + ((r.data.item || r.data).result || ""),
        !((r.data.item || r.data).ok));
      btn.disabled = false;
    }).catch(function (e) {
      flash("对账请求失败：" + e.message, true);
      btn.disabled = false;
    });
  }

  /* ---------------- 总装 ---------------- */

  function renderBoard(board) {
    boardCache = board;
    renderCutStatus(board);
    renderRecon(board.reconcile);

    var gradeHost = document.querySelector("[data-dd06-grade-cards]");
    if (gradeHost) {
      renderCards(gradeHost, board.cards, "grade");
    }
    var woHost = document.querySelector("[data-dd06-wo-cards]");
    if (woHost) {
      renderCards(woHost, board.cards, "wo");
    }
    var formalHost = document.querySelector("[data-dd06-formal-set]");
    if (formalHost) {
      renderFormalSet(formalHost, board.formal_set);
    }
    var shadowHost = document.querySelector("[data-dd06-shadow-set]");
    if (shadowHost) {
      renderShadowSet(shadowHost, board.shadow_set);
    }
    var certFpHost = document.querySelector("[data-dd06-cert-fingerprints]");
    if (certFpHost) {
      renderShadowSet(certFpHost, board.shadow_set);
    }
    var ledgerHost = document.querySelector("[data-dd06-cert-ledger]");
    if (ledgerHost) {
      renderLedger(ledgerHost, board.bypass_ledger);
    }
    if (document.querySelector("[data-dd06-exit-cut]")) {
      renderExitCut();
    }
  }

  function loadBoard() {
    return getJSON("/api/dd06/board").then(function (r) {
      renderBoard(r.data);
      return r.data;
    }).catch(function (e) {
      flash("DD06 闸板加载失败：" + e.message, true);
      throw e;
    });
  }

  function detectReadOnly() {
    return fetch("/session-info", { credentials: "same-origin" })
      .then(function (res) { return res.text(); })
      .then(function (t) {
        readOnly = t.indexOf("观察只读") >= 0;
      })
      .catch(function () { readOnly = false; });
  }

  function init() {
    if (!document.querySelector("[data-dd06-mount]")) {
      return;
    }
    document.addEventListener("click", function (ev) {
      var target = ev.target;
      if (!target || !target.closest) {
        return;
      }
      var dg = target.closest("[data-dd06-downgrade]");
      if (dg) {
        ev.preventDefault();
        handleDowngrade(dg);
        return;
      }
      var cl = target.closest("[data-dd06-close]");
      if (cl) {
        ev.preventDefault();
        handleClose(cl);
        return;
      }
      var rc = target.closest("[data-dd06-recon-btn]");
      if (rc) {
        ev.preventDefault();
        handleReconRefresh(rc);
      }
    });

    detectReadOnly().then(function () {
      loadBoard().catch(function () {});
    });
    // 供录屏/验收脚本调用
    window.DD06 = { refresh: loadBoard, board: function () { return boardCache; } };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
