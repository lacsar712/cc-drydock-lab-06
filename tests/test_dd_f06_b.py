"""失败测乙（test_dd_f06_b）：影子对账不得把未闭环影标成可放行假绿。

红相：``seaworth_cert.reconcile_shadow_06`` / 旁路账册读口尚不存在，
对账-06 无函数可调。

绿相要求：
1. 未闭环被拦的影进入适航旁路账册双轨后，对账 run_key=影子对账-06，
   结论「互斥一致」：formal 指纹集与 shadow 指纹集不相交、
   可放行闸键交集为空、假绿数=0、账册↔指纹双轨配对完整；
2. 故障注入：把一条未闭环影篡改为 releasable=1 / 可放行（假绿），
   对账必须亮红（ok=False, fake_green_count>=1）并点名闸键；
3. 总览改读的「旁路降级指纹集」必须剔除假绿行 —— 任何读集合都不得
   把未闭环影呈现为可放行；
4. 假绿面横跨 repair_ticket / defect_triage / seaworth_cert 三服务，
   hull_thickness 只是测厚单点，禁止靠它单点救齐三红
   （闸口不得挂在 hull_thickness 上）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

import dd06_fixture as fx  # noqa: E402


class FailureBShadowReconcileFakeGreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = fx.reset_and_seed()

    def _block_once(self, no: str = "DG-DD06-B-001"):
        from services import defect_triage
        from services.dd06_gate import DowngradeBlocked

        wo = fx.fixture_work_order(self.db)
        defect = fx.fixture_defect(self.db)
        try:
            defect_triage.downgrade_defect(
                {
                    "ship_id": int(wo["ship_id"]),
                    "defect_id": int(defect["id"]),
                    "wo_id": int(wo["id"]),
                    "from_grade": "B",
                    "to_grade": "C",
                    "downgrade_no": no,
                },
                "dispatcher",
            )
        except DowngradeBlocked as exc:
            return exc
        self.fail("未闭环降级必须被拦截并落影")

    def test_01_reconcile_keys_and_clean_state(self) -> None:
        from services import seaworth_cert

        self.assertTrue(hasattr(seaworth_cert, "reconcile_shadow_06"))
        self._block_once()
        recon = seaworth_cert.reconcile_shadow_06()
        self.assertEqual(recon["run_key"], fx.RECON_KEY)
        self.assertEqual(recon["signature"], fx.BONE_SIGNATURE)
        self.assertTrue(recon["ok"], f"干净态对账必须互斥一致: {recon}")
        self.assertEqual(recon["result"], "互斥一致")
        self.assertEqual(recon["fake_green_count"], 0)
        self.assertEqual(recon["overlap_fingerprints"], [])
        self.assertEqual(recon["releasable_overlap_keys"], [])
        self.assertEqual(recon["track_pair_missing"], 0)

    def test_02_formal_and_shadow_sets_are_disjoint_reads(self) -> None:
        from services.dd06_gate import list_formal_downgrades, list_shadow_fingerprints

        self._block_once("DG-DD06-B-002")
        formal = list_formal_downgrades()
        shadow = list_shadow_fingerprints()
        self.assertIsInstance(formal, list)
        self.assertIsInstance(shadow, list)
        formal_fps = {r["fingerprint"] for r in formal}
        shadow_fps = {r["fingerprint"] for r in shadow}
        self.assertEqual(formal_fps & shadow_fps, set(), "两套指纹集必须互斥")
        # 影集合里的每一条都必须自带不可放行标记
        for row in shadow:
            self.assertEqual(row["set_name"], fx.SHADOW_SET_NAME)
            self.assertEqual(row["is_fake_green"], 0)
            self.assertEqual(row["releasable"], 0)

    def test_03_fake_green_shadow_must_light_red_in_reconcile(self) -> None:
        from services import seaworth_cert

        self._block_once("DG-DD06-B-003")
        # 故障注入：模拟「对账把未闭环影标可放行假绿」
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE dd06_bypass_ledger SET releasable = 1, verdict = '可放行-假绿' "
                "WHERE gate_key = ? AND id = (SELECT MAX(id) FROM dd06_bypass_ledger WHERE gate_key = ?)",
                (fx.FIXTURE_GATE_KEY, fx.FIXTURE_GATE_KEY),
            )
            conn.execute(
                "UPDATE dd06_bypass_fingerprints SET is_fake_green = 1 "
                "WHERE gate_key = ? AND id = (SELECT MAX(id) FROM dd06_bypass_fingerprints WHERE gate_key = ?)",
                (fx.FIXTURE_GATE_KEY, fx.FIXTURE_GATE_KEY),
            )
        recon = seaworth_cert.reconcile_shadow_06()
        self.assertFalse(recon["ok"], "出现假绿时对账必须亮红，不得判绿")
        self.assertEqual(recon["result"], "假绿异常")
        self.assertGreaterEqual(recon["fake_green_count"], 1)
        self.assertIn(fx.FIXTURE_GATE_KEY, recon["fake_green_keys"])

    def test_04_overview_shadow_set_excludes_fake_green(self) -> None:
        from services import seaworth_cert
        from services.dd06_gate import list_shadow_fingerprints

        self._block_once("DG-DD06-B-004")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE dd06_bypass_ledger SET releasable = 1, verdict = '可放行-假绿' "
                "WHERE gate_key = ? AND id = (SELECT MAX(id) FROM dd06_bypass_ledger WHERE gate_key = ?)",
                (fx.FIXTURE_GATE_KEY, fx.FIXTURE_GATE_KEY),
            )
        shadow = list_shadow_fingerprints()
        rogue = [r for r in shadow if r.get("gate_key") == fx.FIXTURE_GATE_KEY and r.get("releasable") == 1]
        self.assertEqual(rogue, [], "总览改读的旁路指纹集绝不能带出假绿可放行影")
        ledger = seaworth_cert.list_bypass_ledger()
        self.assertTrue(any(r["gate_key"] == fx.FIXTURE_GATE_KEY for r in ledger), "账册轨仍留痕可查")

    def test_05_fix_surface_spans_three_services_not_hull_single_point(self) -> None:
        from services import defect_triage, repair_ticket, seaworth_cert, hull_thickness

        self.assertTrue(callable(getattr(repair_ticket, "closure_dependency_view", None)))
        self.assertTrue(callable(getattr(defect_triage, "downgrade_defect", None)))
        self.assertTrue(callable(getattr(seaworth_cert, "reconcile_shadow_06", None)))
        # hull_thickness 保持测厚本职，不承载降级闸
        self.assertFalse(hasattr(hull_thickness, "downgrade_defect"))
        import inspect
        gate_src = inspect.getsource(__import__("services.dd06_gate", fromlist=["x"]))
        self.assertNotIn("hull_thickness", gate_src, "闸口不得单点挂在 hull_thickness")


if __name__ == "__main__":
    unittest.main(verbosity=2)
