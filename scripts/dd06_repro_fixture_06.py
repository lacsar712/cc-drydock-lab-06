#!/usr/bin/env python3
"""drydock-06 夹具复现脚本：工单未闭环却降级放行。

用法：
    python3 scripts/dd06_repro_fixture_06.py

红阶段（实现前）：在全新临时库上复现远航十八未闭环工单，并探测到
「工单未闭环禁降级闸」不存在 -> 明确打印 REPRO_RED。
实现后再跑：同一夹具会被闸口拦截并双写旁路影 -> 打印 REPRO_GREEN_BLOCKED。

只依赖标准库 + 后端服务层。
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))


def main() -> int:
    import dd06_fixture as fx

    db = fx.reset_and_seed()
    report: dict = {
        "bone_signature": fx.BONE_SIGNATURE,
        "fixture_key": fx.FIXTURE_KEY,
        "scenario": "远航十八 工单未闭环却降级放行",
    }

    ship = fx.fixture_ship(db)
    if ship is None:
        print(json.dumps({"fatal": "种子缺少远航十八"}, ensure_ascii=False))
        return 2
    report["ship"] = {"id": ship["id"], "name": ship["ship_name"], "imo": ship["imo_code"]}

    defect = fx.fixture_defect(db)
    wo = fx.fixture_work_order(db)

    # 旧种子没有 06 夹具时，用既有服务把现场补记06 的场景搭出来
    if defect is None:
        from services.defect_triage import grade_defect, confirm_defect

        defect = grade_defect(
            {
                "ship_id": int(ship["id"]),
                "defect_code": fx.FIXTURE_DEFECT_CODE,
                "location": "油舱左舷第6肋位",
                "grade": "B",
                "description": "复现夹具：未闭环工单拟降级放行",
                "status": "待复核",
            },
            "dispatcher",
        )
        defect = confirm_defect(int(defect["id"]), "dispatcher")
    if wo is None:
        from services.repair_ticket import open_work_order

        wo = open_work_order(
            {
                "ship_id": int(ship["id"]),
                "wo_no": fx.FIXTURE_WO_NO,
                "defect_id": int(defect["id"]),
                "trade": "船体",
                "scope_text": "复现夹具：油舱肋板换板（闭环依赖）",
                "status": "施工中",
                "started_at": "2026-05-10 08:00:00",
            },
            "dispatcher",
        )

    report["defect"] = {"id": defect["id"], "code": defect["defect_code"], "grade": defect["grade"], "status": defect["status"]}
    report["work_order"] = {
        "id": wo["id"],
        "wo_no": wo["wo_no"],
        "status": wo["status"],
        "closed_at": wo.get("closed_at"),
        "unclosed": wo["status"] != "已关闭" or not wo.get("closed_at"),
    }
    report["gate_key"] = fx.FIXTURE_GATE_KEY

    # 探测闸口是否存在
    gate_module = None
    gate_error = None
    try:
        from services import dd06_gate  # noqa: F401

        gate_module = "services.dd06_gate"
    except Exception as exc:  # noqa: BLE001
        gate_error = f"{type(exc).__name__}: {exc}"

    from services import defect_triage

    has_write_port = callable(getattr(defect_triage, "downgrade_defect", None))
    report["gate_module"] = gate_module
    report["gate_import_error"] = gate_error
    report["downgrade_write_port"] = has_write_port

    if gate_module is None or not has_write_port:
        report["verdict"] = "REPRO_RED"
        report["message"] = (
            "夹具已复现：远航十八工单未闭环；但「工单未闭环禁降级闸」"
            "与降级写口不存在，旧链路可直接降级放行（功能06 缺口）。"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("\n=== REPRO_RED: 先见红，随后才允许改码 ===")
        return 1  # 红相：以非零退出标记复现成功捕获缺陷

    # 实现后：同一夹具必须被拦
    from services.dd06_gate import DowngradeBlocked

    try:
        defect_triage.downgrade_defect(
            {
                "ship_id": int(ship["id"]),
                "defect_id": int(defect["id"]),
                "wo_id": int(wo["id"]),
                "from_grade": "B",
                "to_grade": "C",
                "downgrade_no": "DG-REPRO-06",
            },
            "dispatcher",
        )
        report["verdict"] = "REPRO_BAD_GREEN"
        report["message"] = "闸口存在但未拦截未闭环降级 —— 仍为假绿！"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 3
    except DowngradeBlocked as exc:
        report["verdict"] = "REPRO_GREEN_BLOCKED"
        report["block_code"] = exc.code
        report["shadow_fingerprint"] = (exc.shadow or {}).get("fingerprint")
        report["message"] = "未闭环降级已被禁降级闸拦截，并双写旁路影。"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("\n=== REPRO_GREEN_BLOCKED: 夹具复现路径已收口 ===")
        return 0
    except Exception:  # noqa: BLE001
        report["verdict"] = "REPRO_ERROR"
        report["traceback"] = traceback.format_exc()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
