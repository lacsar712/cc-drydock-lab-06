(function () {
  "use strict";
  var PAGE = "dock_intake.js";
  var UI = window.DrydockUI;
  function loadRows() {
    return UI.apiGet("/api/dock-applications").then(function (payload) {
      var items = payload.items || [];
      if (payload.alerts && payload.alerts.length) {
        console.info(PAGE, "alerts", payload.alerts.length);
      }
      return items;
    });
  }
  function render() {
    loadRows().then(function (items) {
      UI.renderTable("data-table", [
        { key: 'apply_no', label: '申请号' },
        { key: 'ship_name', label: '船名' },
        { key: 'planned_berth', label: '计划坞位' },
        { key: 'status', label: '状态' },
        { key: 'priority', label: '优先级' },
      ], items);
    }).catch(function (err) {
      UI.flash(err.message || "加载失败", true);
    });
  }
  function buildForm() {
    var host = document.getElementById("form-fields");
    if (!host) { return; }
    host.innerHTML = "";
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船舶ID ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "ship_id";
      input.dataset.key = "ship_id";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "申请号 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "apply_no";
      input.dataset.key = "apply_no";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "坞位 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "planned_berth";
      input.dataset.key = "planned_berth";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "计划开始 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "planned_start";
      input.dataset.key = "planned_start";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "计划结束 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "planned_end";
      input.dataset.key = "planned_end";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "优先级 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "priority";
      input.dataset.key = "priority";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
  }
  function readForm() {
    var data = {};
    document.querySelectorAll("[data-key]").forEach(function (node) {
      var key = node.dataset.key;
      if (node.type === "number") {
        data[key] = Number(node.value);
      } else {
        data[key] = node.value;
      }
    });
    return data;
  }
  document.getElementById("action-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var body = readForm();
    UI.apiPost("/api/dock-applications", body).then(function () {
      UI.flash("已写入坞检库", false);
      render();
    }).catch(function (err) {
      UI.flash(err.message, true);
    });
  });
  document.addEventListener('DOMContentLoaded', function () {
    buildForm();
    render();
  });
})();
