"""Seed populates >=5 business tables."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
os.environ["DRYDOCK_DATA"] = tempfile.mkdtemp(prefix="drydock-test-")


class SeedTest(unittest.TestCase):
    def test_seed_fills_tables(self) -> None:
        import db
        import seed

        db.DB_PATH.unlink(missing_ok=True)
        seed.seed_data()
        counts = seed.seed_counts()
        filled = sum(1 for k, v in counts.items() if v > 0)
        self.assertGreaterEqual(filled, 5)
        self.assertGreaterEqual(counts.get("ships", 0), 1)
        self.assertGreaterEqual(counts.get("dock_applications", 0), 1)


if __name__ == "__main__":
    unittest.main()