"""Extra files added to the 76 FILES DOWNLOADER from Portal Downloads."""
import datetime as dt
import gzip
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(REPO))

from core import files70, files70_extra  # noqa: E402


class Ctx:
    cancelled = False

    def __init__(self):
        self.lines = []

    def log(self, m):
        self.lines.append(m)


class ExtraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"FILES76_DIR": self.tmp.name})
        self.env.start()
        self.d = dt.date(2026, 12, 14)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def add(self, **kw):
        raw = {"name": "NCL Pos", "source": "member", "segment": "CO", "folder": "Reports",
               "filename": "Position_{member}_{YYYYMMDD}.csv.gz"}
        raw.update(kw)
        return files70_extra.save(raw)

    def test_default_unchanged(self):
        base = [it for it in files70.plan(self.d, "06436", "56720")]
        self.assertFalse(any(it["group"] == "extra" for it in base))
        st = files70.status(self.d)
        self.assertNotIn("extra", [g["key"] for g in st["groups"]])

    def test_add_plan_status_and_validation(self):
        e = self.add()
        items = [it for it in files70.plan(self.d, "06436", "56720") if it["group"] == "extra"]
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["remote"], "Position_06436_20261214.csv.gz")
        self.assertEqual(it["name"], "Position_06436_20261214.csv")
        self.assertEqual((it["sub"], it["seg"], it["kind"]), ("CO", "CO", "member"))
        self.assertIn("extra", [g["key"] for g in files70.status(self.d)["groups"]])
        with self.assertRaises(ValueError):
            self.add()                                   # duplicate
        with self.assertRaises(ValueError):
            self.add(name="x", filename="a_{nope}.csv")   # unknown placeholder
        files70_extra.delete(e["id"])
        self.assertEqual(files70_extra.load(), [])

    def test_fetch_saves_unpacked_and_reports_missing(self):
        self.add()
        self.add(name="Other", filename="Other_{YYYYMMDD}.csv.gz")
        items = [it for it in files70.plan(self.d, "06436", "56720") if it["group"] == "extra"]
        base = Path(self.tmp.name) / "day"

        def fake(kind, seg, folder, fname, dest, ctx, date=None):
            if fname.startswith("Other"):
                return None
            p = Path(dest) / fname
            p.write_bytes(gzip.compress(b"a,b\n1,2\n"))
            return p
        with mock.patch("core.scheduler.nse.download", side_effect=fake):
            miss = files70_extra.fetch(items, base, Ctx())
        self.assertEqual(miss, ["Other_20261214.csv"])
        self.assertEqual((base / "CO" / "Position_06436_20261214.csv").read_bytes(), b"a,b\n1,2\n")
        got = files70.find(items[0], base)
        self.assertIsNotNone(got)


if __name__ == "__main__":
    unittest.main()
