"""ENTERPRISE RISK > DATA FILE store (core/er_datafile.py)."""
import datetime as dt
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import er_datafile as D  # noqa: E402


def make_csv(path: Path, rows=150, tag="a"):
    head = ",".join(D.EXPECTED)
    lines = [head] + [",".join([str(i), f"Co {i}{tag}"] + ["x"] * 17) for i in range(rows)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ER_DATAFILE_DIR": str(Path(self.t.name) / "store")})
        self.env.start()
        self.src = Path(self.t.name) / "src"
        self.src.mkdir()

    def tearDown(self):
        self.env.stop()
        self.t.cleanup()

    def imp(self, name, tag="a", replace=False, rows=150):
        p = self.src / (name + ".part")
        make_csv(p, rows, tag)
        return D.finish_import(p, name, D.check_name(name), "t", replace)

    def test_name_and_date(self):
        self.assertEqual(D.check_name("DATA_FILE_15122026.csv"), dt.date(2026, 12, 15))
        for bad in ("foo.csv", "DATA_FILE_31022026.csv", "DATA_FILE_15122099.csv"):
            with self.assertRaises(ValueError):
                D.check_name(bad)

    def test_import_same_exists_replace_delete(self):
        self.assertEqual(self.imp("DATA_FILE_10122026.csv")["status"], "added")
        self.assertEqual(self.imp("DATA_FILE_10122026.csv")["status"], "same")
        r = self.imp("DATA_FILE_10122026.csv", tag="b")
        self.assertEqual(r["status"], "exists")
        self.assertFalse(r["ok"])
        self.assertEqual(self.imp("DATA_FILE_10122026.csv", tag="b", replace=True)["status"], "replaced")
        self.assertEqual(len(list((D.data_dir() / "versions").rglob("*.csv"))), 1)
        D.delete_day(dt.date(2026, 12, 10))
        self.assertEqual(D.entries(), [])
        with self.assertRaises(KeyError):
            D.delete_day(dt.date(2026, 12, 10))

    def test_bad_files_refused(self):
        p = self.src / "x.part"
        p.write_text("a,b\n1,2\n")
        self.assertEqual(D.finish_import(p, "DATA_FILE_10122026.csv", dt.date(2026, 12, 10))["status"], "refused")
        make_csv(p, rows=10)
        self.assertEqual(D.finish_import(p, "DATA_FILE_10122026.csv", dt.date(2026, 12, 10))["status"], "refused")
        self.assertEqual(D.entries(), [])

    def test_export_zip_and_status(self):
        for n in ("DATA_FILE_09122026.csv", "DATA_FILE_10122026.csv", "DATA_FILE_11112026.csv"):
            self.imp(n)
        z = D.make_zip(dt.date(2026, 12, 1), dt.date(2026, 12, 31), "csv")
        with zipfile.ZipFile(z) as zf:
            self.assertEqual(sorted(zf.namelist()), ["DEC_2026/DATA_FILE_09122026.csv", "DEC_2026/DATA_FILE_10122026.csv"])
        with self.assertRaises(FileNotFoundError):
            D.make_zip(dt.date(2025, 1, 1), dt.date(2025, 1, 5))
        s = D.status()
        self.assertEqual((s["count"], s["latest"]), (3, "2026-12-10"))
        self.assertEqual(D.file_path(dt.date(2026, 12, 9)).name, "DATA_FILE_09122026.csv")


if __name__ == "__main__":
    unittest.main()
