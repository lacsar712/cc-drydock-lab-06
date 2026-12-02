"""失败测甲（test_dd_f06_a）：夹具「工单未闭环却降级放行」先红。

钉死主能力：主链路 = 工单未闭环禁降级闸（drydock-06-工单未闭环禁降级闸）。

红相（改码前必须先见到）：
- 种子里没有远航十八 DD06 未闭环工单/缺陷夹具；
- ``defect_triage.downgrade_defect`` 降级写口与 ``services.dd06_gate`` 闸不存在；
- 因而「工单未闭环却降级放行」在旧代码上没有任何拦截，降级正式仍会成。

绿相（实现后）要求：
1. 夹具可复现：远航十八 WO-YH18-DD06 施工中、closed_at 为空；
2. 未闭环降级写口必须抛 DowngradeBlocked(code=WO_NOT_CLOSED)，
   降级正式集合不得出现该 gate_key（降级正式仍成 = 假红，绝不可）；
3. 同事务双写两轨：适航旁路账册 + 旁路降级指纹各一行，releasable=0；
4. 闭环灯读口只认闭环依赖字段：未闭环 red、已闭环 green、依赖缺失 grey；
   灰灯不算过关（fail-closed）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

import dd06_fixture as fx  # noqa: E402


class FailureAFixtureRedThenGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = fx.reset_and_seed()

    def test_00_fixture_key_and_bone_signature_are_pinned(self) -> None:
        self.assertEqual(fx.FIXTURE_KEY, "工单未闭环却降级放行")
        self.assertEqual(fx.BONE_SIGNATURE, "drydock-06-工单未闭环禁降级闸")
        self.assertTrue(fx.BONE_SIGNATURE.startswith("drydock-06-"))
        self.assertIn("工单未闭环禁降级闸", fx.BONE_SIGNATURE)

    def test_01_fixture_yuanhang18_unclosed_wo_exists(self) -> None:
        ship = fx.fixture_ship(self.db)
        self.assertIsNotNone(ship, "种子必须含远航十八")
        self.assertEqual(ship["ship_name"], "远航十八")
        wo = fx.fixture_work_order(self.db)
        self.assertIsNotNone(wo, "夹具工单 WO-YH18-DD06 必须由夹具/种子落地")
        self.assertEqual(wo["wo_no"], fx.FIXTURE_WO_NO)
        self.assertNotEqual(wo["status"], "已关闭", "夹具前提：工单未闭环")
        self.assertIsNone(wo["closed_at"], "夹具前提：closed_at 为空")
        defect = fx.fixture_defect(self.db)
        self.assertIsNotNone(defect, "夹具缺陷 DEF-YH18-DD06 必须存在")
        self.assertEqual(defect["ship_id"], ship["id"])

    def test_02_unclosed_downgrade_is_blocked_formal_write_must_not_land(self) -> None:
        from services import defect_triage
        from services.dd06_gate import DowngradeBlocked

        wo = fx.fixture_work_order(self.db)
        defect = fx.fixture_defect(self.db)
        self.assertTrue(hasattr(defect_triage, "downgrade_defect"), "缺陷分级页必须有降级写口")

        with self.assertRaises(DowngradeBlocked) as ctx:
            defect_triage.downgrade_defect(
                {
                    "ship_id": int(wo["ship_id"]),
                    "defect_id": int(defect["id"]),
                    "wo_id": int(wo["id"]),
                    "from_grade": defect["grade"],
                    "to_grade": "C",
                    "downgrade_no": "DG-DD06-A-001",
                },
                "dispatcher",
            )
        blocked = ctx.exception
        self.assertEqual(blocked.code, fx.CODE_WO_NOT_CLOSED)
        self.assertEqual(blocked.gate_key, fx.FIXTURE_GATE_KEY)
        # 失败测甲核心：降级正式不得仍成
        formal = fx.count_table(
            self.db,
            "dd06_formal_downgrades",
            "WHERE gate_key = ?",
            (fx.FIXTURE_GATE_KEY,),
        )
        self.assertEqual(formal, 0, "工单未闭环时降级正式写口必须零落库")
        from services.dd06_gate import list_formal_downgrades

        formal_set = list_formal_downgrades()
        self.assertFalse(
            any(r.get("gate_key") == fx.FIXTURE_GATE_KEY for r in formal_set),
            "可降级正式集合不得混入未闭环闸键",
        )

    def test_03_blocked_attempt_double_writes_bypass_two_tracks_same_txn(self) -> None:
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
                    "downgrade_no": "DG-DD06-A-002",
                },
                "dispatcher",
            )
            self.fail("未闭环降级必须被闸拦截")
        except Exception as exc:  # noqa: BLE001
            self.assertEqual(type(exc).__name__, "DowngradeBlocked")
            shadow = getattr(exc, "shadow", None)
            self.assertIsNotNone(shadow, "拦截响应必须带回旁路影指纹")

        ledger_n = fx.count_table(self.db, "dd06_bypass_ledger", "WHERE gate_key = ?", (fx.FIXTURE_GATE_KEY,))
        fp_n = fx.count_table(
            self.db,
            "dd06_bypass_fingerprints",
            "WHERE gate_key = ?",
            (fx.FIXTURE_GATE_KEY,),
        )
        self.assertGreaterEqual(ledger_n, 1, "适航旁路账册轨必须双写")
        self.assertGreaterEqual(fp_n, 1, "旁路降级指纹轨必须双写")
        with self.db.connect() as conn:
            row = fx.q_one(
                conn,
                "SELECT l.*, f.fingerprint AS fp FROM dd06_bypass_ledger l "
                "JOIN dd06_bypass_fingerprints f ON f.ledger_id = l.id "
                "WHERE l.gate_key = ? ORDER BY l.id DESC LIMIT 1",
                (fx.FIXTURE_GATE_KEY,),
            )
        self.assertIsNotNone(row)
        self.assertEqual(row["releasable"], 0, "旁路影恒为不可放行（防假绿）")
        self.assertEqual(row["verdict"], "拦截-工单未闭环")
        self.assertTrue(row["fp"].startswith("FP-SHADOW-"))

    def test_04_closure_light_red_then_green_after_close_and_grey_missing(self) -> None:
        from services import repair_ticket
        from services.dd06_gate import get_closure_card, DowngradeBlocked

        wo = fx.fixture_work_order(self.db)
        card = get_closure_card(wo_id=int(wo["id"]))
        self.assertEqual(card["gate_key"], fx.FIXTURE_GATE_KEY)
        self.assertFalse(card["is_closed"])
        self.assertEqual(card["light"], "red", "未闭环必须亮红灯，灰亮/亮绿都不算")
        self.assertEqual(card["closure_field"], "closed_at")

        # 闭环依赖读口分区：repair_ticket 必须暴露独立读口
        view = repair_ticket.closure_dependency_view(int(wo["id"]))
        self.assertEqual(view["light"], "red")
        self.assertIn("gate_key", view)

        # 关单同窗后灯转绿
        closed = repair_ticket.close_work_order(int(wo["id"]), "工单席")
        self.assertEqual(closed["status"], "已关闭")
        self.assertIsNotNone(closed["closed_at"])
        card2 = get_closure_card(wo_id=int(wo["id"]))
        self.assertTrue(card2["is_closed"])
        self.assertEqual(card2["light"], "green")

        # 依赖缺失 = 灰灯，fail-closed，降级仍拒
        grey = get_closure_card(wo_id=999999)
        self.assertEqual(grey["light"], "grey")
        self.assertFalse(grey["dependency_exists"])
        from services import defect_triage

        with self.assertRaises(DowngradeBlocked) as ctx:
            defect_triage.downgrade_defect(
                {"ship_id": int(fx.fixture_ship(self.db)["id"]), "wo_id": 999999,
                 "from_grade": "B", "to_grade": "C", "downgrade_no": "DG-DD06-A-GREY"},
                "dispatcher",
            )
        self.assertEqual(ctx.exception.code, fx.CODE_CLOSURE_DEP_MISSING)

    def test_05_after_closure_downgrade_formal_edge_succeeds(self) -> None:
        from services import defect_triage, repair_ticket
        from services.dd06_gate import list_formal_downgrades

        wo = fx.fixture_work_order(self.db)
        defect = fx.fixture_defect(self.db)
        repair_ticket.close_work_order(int(wo["id"]), "工单席")
        result = defect_triage.downgrade_defect(
            {
                "ship_id": int(wo["ship_id"]),
                "defect_id": int(defect["id"]),
                "wo_id": int(wo["id"]),
                "from_grade": "B",
                "to_grade": "C",
                "downgrade_no": "DG-DD06-A-FORMAL",
            },
            "dispatcher",
        )
        self.assertEqual(result["edge"], "formal")
        formal = result["formal"]
        self.assertEqual(formal["status"], "正式降级")
        self.assertEqual(formal["closure_state"], "已闭环")
        self.assertTrue(formal["fingerprint"].startswith("FP-FORMAL-"))
        keys = {r["gate_key"] for r in list_formal_downgrades()}
        self.assertIn(fx.FIXTURE_GATE_KEY, keys)


if __name__ == "__main__":
    unittest.main(verbosity=2)
