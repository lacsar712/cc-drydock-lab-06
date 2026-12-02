(function () {
  "use strict";
  var PAGE = "repair_orders.js";
  var UI = window.DrydockUI;
  function loadRows() {
    return UI.apiGet("/api/work-orders").then(function (payload) {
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
        { key: 'wo_no', label: '工单号' },
        { key: 'ship_name', label: '船名' },
        { key: 'trade', label: '工种' },
        { key: 'status', label: '状态' },
        { key: 'scope_text', label: '作业范围' },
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
      lbl.textContent = "工单号 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "wo_no";
      input.dataset.key = "wo_no";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "工种 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "trade";
      input.dataset.key = "trade";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "作业范围 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "scope_text";
      input.dataset.key = "scope_text";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "关联缺陷ID ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "defect_id";
      input.dataset.key = "defect_id";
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
    UI.apiPost("/api/work-orders", body).then(function () {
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
