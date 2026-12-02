"""争用失败测（test_dd_f06_c）：关单与降级同窗并发，不得双成互盖放行集。

红相：闸口/降级写口不存在，并发下旧链路（无闭环依赖校验）会让
「关单」与「降级放行」同窗双成，可放行集合被互盖。

绿相要求（每对独立工单 + Barrier 齐发，N 对并发）：
- 降级只有两种合法结局：
  * formal 成功：其事务内读到的闭环状态必须是「已闭环」，正式行
    closure_state='已闭环'，该 gate_key 落可降级正式集合；
  * 被拦 DowngradeBlocked(WO_NOT_CLOSED)：落旁路双轨影，releasable=0，
    该 gate_key 无正式行；
- 不允许出现「降级正式成功」而决策瞬间工单未闭环的双成；
- 汇总：formal 数 + shadow 数 == 并发对数（每次降级恰好一条边）；
  对账 ok、假绿 0、可放行键交集为空；
- 不允许 sqlite database is locked 之类的争用异常逃逸（busy_timeout +
  BEGIN IMMEDIATE 串行化）。

HTTP 级双席并发由 scripts/race_dd_close_grade_06.py 承担（双席：
工单闭环席 / 缺陷分级降级席），本测钉服务层线性化不变量。
"""
from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

import dd06_fixture as fx  # noqa: E402

PAIRS = 8


class ContentionCloseGradeRace(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = fx.reset_and_seed()

    def _run_round(self, round_idx: int):
        from services import defect_triage, repair_ticket
        from services.dd06_gate import DowngradeBlocked

        outcomes: list[dict] = []
        errors: list[BaseException] = []
        barrier = threading.Barrier(2)
        wo = fx.make_race_wo(self.db, round_idx, 0, tag="C")
        wid = int(wo["id"])
        gate_key = f"DD06-CLOSURE-DEP:{wo['wo_no']}"

        def seat_close() -> None:
            try:
                barrier.wait(timeout=10)
                row = repair_ticket.close_work_order(wid, "race-工单闭环席")
                outcomes.append({"seat": "close", "ok": True, "status": row.get("status")})
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        def seat_grade() -> None:
            try:
                barrier.wait(timeout=10)
                try:
                    res = defect_triage.downgrade_defect(
                        {
                            "ship_id": int(wo["ship_id"]),
                            "wo_id": wid,
                            "from_grade": "B",
                            "to_grade": "C",
                            "downgrade_no": f"DG-RACEC-R{round_idx}-{wid}",
                        },
                        "race-缺陷分级席",
                    )
                    outcomes.append(
                        {
                            "seat": "grade",
                            "edge": "formal",
                            "closure_state": res["formal"].get("closure_state"),
                            "gate_key": res["formal"].get("gate_key"),
                        }
                    )
                except DowngradeBlocked as exc:
                    outcomes.append(
                        {
                            "seat": "grade",
                            "edge": "shadow-blocked",
                            "code": exc.code,
                            "gate_key": exc.gate_key,
                            "closure_light": (exc.closure or {}).get("light"),
                        }
                    )
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        t1 = threading.Thread(target=seat_close, name="race-close-seat")
        t2 = threading.Thread(target=seat_grade, name="race-grade-seat")
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)
        self.assertFalse(t1.is_alive() or t2.is_alive(), "并发线程超时未结束")
        self.assertEqual(errors, [], f"争用不得抛锁/其他异常: {errors!r}")
        grade = next(o for o in outcomes if o["seat"] == "grade")
        close = next(o for o in outcomes if o["seat"] == "close")
        self.assertEqual(close["status"], "已关闭")

        with self.db.connect() as conn:
            formal_row = fx.q_one(
                conn, "SELECT * FROM dd06_formal_downgrades WHERE gate_key = ?", (gate_key,)
            )
            shadow_n = fx.count_table(
                self.db, "dd06_bypass_fingerprints", "WHERE gate_key = ?", (gate_key,)
            )
            wo_row = fx.q_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (wid,))

        if grade["edge"] == "formal":
            # 双成防线：正式降级成立时，决策闭环态必须是已闭环，且正式行存在
            self.assertEqual(grade["closure_state"], "已闭环")
            self.assertIsNotNone(formal_row)
            self.assertEqual(formal_row["closure_state"], "已闭环")
            self.assertEqual(shadow_n, 0, "同一窗口不应同时落影")
        else:
            self.assertEqual(grade["code"], fx.CODE_WO_NOT_CLOSED)
            self.assertEqual(grade["closure_light"], "red")
            self.assertIsNone(formal_row, "被拦时不得有正式降级行（防互盖）")
            self.assertGreaterEqual(shadow_n, 1)
        # 无论谁先，关单席最终都把工单闭环
        self.assertEqual(wo_row["status"], "已关闭")
        return grade["edge"]

    def test_01_eight_pairs_concurrent_no_double_success(self) -> None:
        edges = [self._run_round(i) for i in range(PAIRS)]
        formal = edges.count("formal")
        shadow = edges.count("shadow-blocked")
        self.assertEqual(formal + shadow, PAIRS, "每次降级必须恰好走一条边")
        # 竞态下两种顺序都可能出现；关键是不变量而非固定顺序
        self.assertGreaterEqual(formal + shadow, PAIRS)

        from services import seaworth_cert

        recon = seaworth_cert.reconcile_shadow_06()
        self.assertTrue(recon["ok"], f"争用汇总对账必须互斥一致: {recon}")
        self.assertEqual(recon["fake_green_count"], 0)
        self.assertEqual(recon["releasable_overlap_keys"], [])

    def test_02_race_key_pinned_for_dual_seat_script(self) -> None:
        self.assertEqual(fx.RACE_KEY, "race_dd_close_grade_06")
        script = fx.WORKSPACE / "scripts" / "race_dd_close_grade_06.py"
        self.assertTrue(script.is_file(), "并发双请求脚本 race_dd_close_grade_06 必须就位")


if __name__ == "__main__":
    unittest.main(verbosity=2)
