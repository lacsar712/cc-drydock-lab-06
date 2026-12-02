"""drydock-06 夹具与契约常量（工单未闭环禁降级闸）。

夹具键：``工单未闭环却降级放行``
场景：远航十八（IMO 9456677）存在一张未闭环工单 WO-YH18-DD06，
关联已确认缺陷 DEF-YH18-DD06（B 级）。处置席试图在工单未闭环时
把缺陷降级为 C 并放行 —— 功能06 要求闸口正式写口拒绝、影子双写、
两套读集合互斥。

本模块只依赖标准库与后端服务层，便于用系统 python3 直接跑红/绿测。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
BACKEND = WORKSPACE / "backend"
REPORTS = WORKSPACE / "reports"
sys.path.insert(0, str(BACKEND))

# ---- 骨签 / 夹具键 / 脚本键（任务卡钉死的字面量） ----
BONE_SIGNATURE = "drydock-06-工单未闭环禁降级闸"
GATE_NAME = "工单未闭环禁降级闸"
FIXTURE_KEY = "工单未闭环却降级放行"
FIXTURE_KEY_FULL = "drydock-06:fixture:工单未闭环却降级放行"
RACE_KEY = "race_dd_close_grade_06"
RECON_KEY = "影子对账-06"

FORMAL_SET_NAME = "可降级正式集合"
SHADOW_SET_NAME = "旁路降级指纹集"

SHIP_NAME = "远航十八"
SHIP_IMO = "9456677"
FIXTURE_DEFECT_CODE = "DEF-YH18-DD06"
FIXTURE_WO_NO = "WO-YH18-DD06"
FIXTURE_GATE_KEY = "DD06-CLOSURE-DEP:WO-YH18-DD06"

# 闸码
CODE_WO_NOT_CLOSED = "WO_NOT_CLOSED"
CODE_CLOSURE_DEP_MISSING = "CLOSURE_DEP_MISSING"


def fresh_data_dir(prefix: str = "drydock-dd06-") -> Path:
    path = Path(tempfile.mkdtemp(prefix=prefix))
    os.environ["DRYDOCK_DATA"] = str(path)
    return path


def reset_and_seed():
    """用全新临时库重建 schema + 种子（含远航十八 06 夹具），返回 db 模块。"""
    fresh_data_dir()
    import db

    db.DATA_DIR = Path(os.environ["DRYDOCK_DATA"])
    db.DB_PATH = db.DATA_DIR / "drydock.sqlite3"
    db.ensure_data_dir()
    db.init_schema()
    import seed

    seed.seed_data()
    return db


def q_one(conn, sql: str, params: tuple = ()):
    import db

    return db.fetch_one(conn, sql, params)


def fixture_ship(db):
    with db.connect() as conn:
        return q_one(
            conn,
            "SELECT * FROM ships WHERE ship_name = ? OR imo_code = ?",
            (SHIP_NAME, SHIP_IMO),
        )


def fixture_defect(db):
    with db.connect() as conn:
        return q_one(conn, "SELECT * FROM defect_grades WHERE defect_code = ?", (FIXTURE_DEFECT_CODE,))


def fixture_work_order(db):
    with db.connect() as conn:
        return q_one(conn, "SELECT * FROM repair_work_orders WHERE wo_no = ?", (FIXTURE_WO_NO,))


def count_table(db, table: str, where: str = "", params: tuple = ()) -> int:
    with db.connect() as conn:
        row = q_one(conn, f"SELECT COUNT(*) AS n FROM {table} {where}", params)
        return int(row["n"]) if row else 0


def make_race_wo(db, round_idx: int, pair_idx: int, tag: str = "") -> dict:
    """为争用测/赛跑新建一张远航十八未闭环工单（独立 gate_key）。"""
    from services.repair_ticket import open_work_order

    wo_no = f"WO-RACE06-{tag}-R{round_idx}-P{pair_idx}"
    return open_work_order(
        {
            "ship_id": int(fixture_ship(db)["id"]),
            "wo_no": wo_no,
            "trade": "船体",
            "scope_text": f"race_dd_close_grade_06 争用工单 {wo_no}",
            "status": "施工中",
        },
        "race-seat-工单席",
    )
