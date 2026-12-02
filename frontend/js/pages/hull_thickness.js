(function () {
  "use strict";
  var PAGE = "hull_thickness.js";
  var UI = window.DrydockUI;
  function loadRows() {
    return UI.apiGet("/api/thickness").then(function (payload) {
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
        { key: 'zone_code', label: '测区' },
        { key: 'reading_mm', label: '读数mm' },
        { key: 'min_allow_mm', label: '最小允许' },
        { key: 'verdict', label: '判定' },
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
      lbl.textContent = "测区编码 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "zone_code";
      input.dataset.key = "zone_code";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "舷侧 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "plate_side";
      input.dataset.key = "plate_side";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "测厚读数 ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "reading_mm";
      input.dataset.key = "reading_mm";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "最小板厚 ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "min_allow_mm";
      input.dataset.key = "min_allow_mm";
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
    UI.apiPost("/api/thickness", body).then(function () {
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
