"""SQLite connection and schema helpers for 坞检台."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DATA_DIR = Path(os.environ.get("DRYDOCK_DATA", "/data"))
DB_PATH = DATA_DIR / "drydock.sqlite3"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    imo_code TEXT NOT NULL UNIQUE,
    ship_name TEXT NOT NULL,
    ship_type TEXT NOT NULL,
    gross_tonnage REAL NOT NULL,
    flag_state TEXT NOT NULL,
    dock_status TEXT NOT NULL DEFAULT '在港待坞',
    last_drydock_at TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dock_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    apply_no TEXT NOT NULL UNIQUE,
    planned_berth TEXT NOT NULL,
    planned_start TEXT NOT NULL,
    planned_end TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待排坞',
    applicant TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS thickness_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    zone_code TEXT NOT NULL,
    plate_side TEXT NOT NULL,
    reading_mm REAL NOT NULL,
    min_allow_mm REAL NOT NULL,
    gauge_serial TEXT,
    taken_at TEXT NOT NULL,
    measured_by TEXT NOT NULL,
    verdict TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS defect_grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    defect_code TEXT NOT NULL,
    location TEXT NOT NULL,
    grade TEXT NOT NULL,
    description TEXT NOT NULL,
    linked_reading_id INTEGER REFERENCES thickness_readings(id),
    status TEXT NOT NULL DEFAULT '待复核',
    graded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repair_work_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    wo_no TEXT NOT NULL UNIQUE,
    defect_id INTEGER REFERENCES defect_grades(id),
    trade TEXT NOT NULL,
    scope_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待派发',
    dispatcher TEXT,
    started_at TEXT,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS seaworth_certificates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    cert_no TEXT NOT NULL UNIQUE,
    cert_kind TEXT NOT NULL,
    issued_at TEXT,
    issued_by TEXT,
    void_reason TEXT,
    superseded_by INTEGER REFERENCES seaworth_certificates(id),
    status TEXT NOT NULL DEFAULT '草案',
    remarks TEXT
);

CREATE TABLE IF NOT EXISTS detention_vault (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    vault_tag TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    held_items TEXT NOT NULL,
    placed_at TEXT NOT NULL,
    released_at TEXT,
    status TEXT NOT NULL DEFAULT '扣留中'
);

CREATE TABLE IF NOT EXISTS exit_surveys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    survey_no TEXT NOT NULL UNIQUE,
    checklist_json TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '待贯验',
    surveyed_by TEXT,
    surveyed_at TEXT,
    gate_clearance TEXT NOT NULL DEFAULT '未放行'
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    detail TEXT,
    created_at TEXT NOT NULL
);

-- ===== drydock-06：工单未闭环禁降级闸 =====
-- 坞检快照表：闭环依赖闸键交此表，闸口每次决策回刷 live 工单状态；
-- 未闭环拒回刷计数 reject_refresh_count 留痕。
CREATE TABLE IF NOT EXISTS dd06_closure_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gate_key TEXT NOT NULL UNIQUE,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    wo_id INTEGER REFERENCES repair_work_orders(id),
    wo_no TEXT NOT NULL,
    defect_id INTEGER REFERENCES defect_grades(id),
    closure_field TEXT NOT NULL DEFAULT 'closed_at',
    closure_state TEXT NOT NULL,
    is_closed INTEGER NOT NULL DEFAULT 0,
    light TEXT NOT NULL DEFAULT 'grey',
    snapshot_source TEXT NOT NULL DEFAULT 'dock-inspection-snapshot',
    snapshot_at TEXT NOT NULL,
    refresh_count INTEGER NOT NULL DEFAULT 0,
    reject_refresh_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 可降级正式集合：只有闭环依赖满足后，降级写口才落此轨。
CREATE TABLE IF NOT EXISTS dd06_formal_downgrades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gate_key TEXT NOT NULL,
    downgrade_no TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL UNIQUE,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    defect_id INTEGER REFERENCES defect_grades(id),
    wo_id INTEGER REFERENCES repair_work_orders(id),
    wo_no TEXT,
    defect_code TEXT,
    from_grade TEXT NOT NULL,
    to_grade TEXT NOT NULL,
    transition TEXT NOT NULL,
    release_set TEXT NOT NULL DEFAULT '可降级正式集合',
    edge TEXT NOT NULL DEFAULT 'formal',
    closure_state TEXT NOT NULL DEFAULT '已闭环',
    closed_evidence TEXT,
    status TEXT NOT NULL DEFAULT '正式降级',
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- 适航旁路账册（影轨一）：未闭环偷降尝试的账册留痕，恒 releasable=0。
CREATE TABLE IF NOT EXISTS dd06_bypass_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ledger_no TEXT NOT NULL UNIQUE,
    attempt_ref TEXT NOT NULL,
    gate_key TEXT NOT NULL,
    ship_id INTEGER NOT NULL,
    defect_id INTEGER,
    wo_id INTEGER,
    wo_no TEXT,
    defect_code TEXT,
    from_grade TEXT NOT NULL,
    to_grade TEXT NOT NULL,
    transition TEXT NOT NULL,
    track TEXT NOT NULL DEFAULT '适航旁路账册',
    verdict TEXT NOT NULL DEFAULT '拦截-工单未闭环',
    releasable INTEGER NOT NULL DEFAULT 0,
    actor TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL,
    reconciled INTEGER NOT NULL DEFAULT 0
);

-- 旁路降级指纹集（影轨二）：与账册同事务双写两轨，供总览改读。
CREATE TABLE IF NOT EXISTS dd06_bypass_fingerprints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    attempt_ref TEXT NOT NULL,
    gate_key TEXT NOT NULL,
    ledger_id INTEGER NOT NULL REFERENCES dd06_bypass_ledger(id),
    ship_id INTEGER NOT NULL,
    defect_code TEXT,
    wo_no TEXT,
    grade_transition TEXT NOT NULL,
    set_name TEXT NOT NULL DEFAULT '旁路降级指纹集',
    is_fake_green INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- 影子对账-06 运行留痕。
CREATE TABLE IF NOT EXISTS dd06_reconcile_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key TEXT NOT NULL,
    signature TEXT NOT NULL,
    ok INTEGER NOT NULL,
    result TEXT NOT NULL,
    formal_count INTEGER NOT NULL DEFAULT 0,
    shadow_count INTEGER NOT NULL DEFAULT 0,
    fake_green_count INTEGER NOT NULL DEFAULT 0,
    detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dd06_snap_gate ON dd06_closure_snapshots(gate_key);
CREATE INDEX IF NOT EXISTS idx_dd06_formal_gate ON dd06_formal_downgrades(gate_key);
CREATE INDEX IF NOT EXISTS idx_dd06_ledger_gate ON dd06_bypass_ledger(gate_key);
CREATE INDEX IF NOT EXISTS idx_dd06_fp_gate ON dd06_bypass_fingerprints(gate_key);
"""


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # 关单/降级同窗并发时，写锁等待而非立刻 database is locked。
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA_SQL)


def fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    return [row_to_dict(r) for r in cur.fetchall()]


def fetch_one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    cur = conn.execute(sql, params)
    row = cur.fetchone()
    return row_to_dict(row) if row else None


def execute(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    cur = conn.execute(sql, params)
    return int(cur.lastrowid or 0)
