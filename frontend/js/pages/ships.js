(function () {
  "use strict";
  var PAGE = "ships.js";
  var UI = window.DrydockUI;
  function loadRows() {
    return UI.apiGet("/api/ships").then(function (payload) {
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
        { key: 'ship_name', label: '船名' },
        { key: 'imo_code', label: 'IMO' },
        { key: 'ship_type', label: '类型' },
        { key: 'dock_status', label: '坞修状态' },
        { key: 'gross_tonnage', label: '总吨' },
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
      lbl.textContent = "IMO编号 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "imo_code";
      input.dataset.key = "imo_code";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船名 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "ship_name";
      input.dataset.key = "ship_name";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船型 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "ship_type";
      input.dataset.key = "ship_type";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "总吨 ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "gross_tonnage";
      input.dataset.key = "gross_tonnage";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船旗 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "flag_state";
      input.dataset.key = "flag_state";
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
    UI.apiPost("/api/ships", body).then(function () {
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
