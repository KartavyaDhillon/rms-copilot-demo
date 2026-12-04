"""Tests for the automatic exit contact clean-up (core/scheduler/exit_cleanup.py). Nothing real is touched.

    python -m unittest tests.test_exit_cleanup -v
"""
import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import openpyxl

from core.scheduler import exit_cleanup as X

NOW = dt.datetime(2026, 12, 3, 10, 0, 0)
EMP = {"name": "Ravi Kumar", "emp_id": "M0214691", "email": "ravi.kumar@mastertrust.co.in", "mobile": "+91 98765 43210"}


def make_master(folder: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["TO", "CC", "BRANCH", "REGIONS"])
    ws.append(["ravi.kumar@mastertrust.co.in, boss@mastertrust.co.in", "rms_del@mastertrust.co.in", None, "RAL"])
    ws.append(["Ravi.Kumar@mastertrust.co.in", "rms_del@mastertrust.co.in", None, "RWA"])
    ws.append(["other@mastertrust.co.in", "rms_del@mastertrust.co.in", None, "RMT"])
    ws2 = wb.create_sheet("CONTACT_AP Details")
    ws2.append(["AP BO CODE", "email", "contact"])
    ws2.append(["B7AIQ", "x@ymail.com", 9876543210])                   # phone typed as a number
    ws2.append(["B7AJF", "y@ymail.com", "9419786271"])
    p = folder / "MAIL LIST.xlsx"
    wb.save(p)
    return p


def rows_of(path: Path):
    wb = openpyxl.load_workbook(path)
    return {ws.title: [[c.value for c in r] for r in ws.iter_rows()] for ws in wb.worksheets}


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.master = self.root / "MASTER"
        self.master.mkdir()
        self.file = make_master(self.master)
        self.out, self.state = self.root / "out", self.root / "state"
        self.out.mkdir()
        self.state.mkdir()
        self.logs, self.warns = [], []
        p = mock.patch.object(X, "master_files", lambda: [self.file])
        p.start()
        self.addCleanup(p.stop)
        self.scan = mock.patch("core.contact_replace.scan", return_value=[])
        self.scan.start()
        self.addCleanup(self.scan.stop)

    def go(self, emps=None, **kw):
        return X.run(emps or [EMP], self.out, self.state, log=self.logs.append, warn=self.warns.append, now=NOW, **kw)

    def report(self):
        ws = openpyxl.load_workbook(self.out / X.LOG_NAME).active
        return [[c.value for c in r] for r in ws.iter_rows(min_row=2)]

    def test_removes_one_of_a_list_and_keeps_the_others(self):
        self.go()
        t = rows_of(self.file)["Sheet1"]
        self.assertEqual(t[1][0], "boss@mastertrust.co.in")
        self.assertEqual(t[3][0], "other@mastertrust.co.in")
        rep = self.report()
        self.assertTrue(any(r[6] == "Removed" and "A2" in r[5] for r in rep))

    def test_only_address_empties_the_cell_and_raises_the_alert(self):
        res = self.go()
        self.assertIsNone(rows_of(self.file)["Sheet1"][2][0])            # case-insensitive match, cell emptied, row kept
        self.assertEqual(rows_of(self.file)["Sheet1"][2][3], "RWA")
        self.assertTrue(res["empty"])
        self.assertTrue(any("EMPTY" in w for w in self.warns))
        self.assertTrue(any("LIST NOW EMPTY" in str(r[7]) for r in self.report()))

    def test_number_cell_phone_removed_and_backup_made(self):
        self.go()
        self.assertIsNone(rows_of(self.file)["CONTACT_AP Details"][1][2])
        self.assertEqual(rows_of(self.file)["CONTACT_AP Details"][2][2], "9419786271")
        self.assertFalse(any("EMPTY" in w and "CONTACT_AP" in w for w in self.warns))      # a single phone cell is not a recipient list
        self.assertEqual(len(list((self.master / X.BACKUP_DIR).glob("MAIL LIST_*.xlsx"))), 1)
        old = rows_of(next((self.master / X.BACKUP_DIR).glob("*.xlsx")))
        self.assertIn("ravi.kumar@mastertrust.co.in", str(old["Sheet1"][1][0]))    # the backup still has the original

    def test_not_found_anywhere_is_recorded(self):
        self.go([{"name": "Nobody", "emp_id": "M1", "email": "nobody@x.com", "mobile": ""}])
        rep = self.report()
        self.assertEqual(len(rep), 1)
        self.assertEqual(rep[0][6], "NOT FOUND anywhere")

    def test_dry_run_changes_nothing(self):
        before = rows_of(self.file)
        with mock.patch.dict(os.environ, {"EXIT_CLEANUP_DRY": "1"}):
            self.go()
        self.assertEqual(rows_of(self.file), before)
        self.assertFalse((self.master / X.BACKUP_DIR).exists())
        self.assertTrue(any("dry run" in str(r[6]) for r in self.report()))

    def test_switch_off_does_nothing(self):
        before = rows_of(self.file)
        with mock.patch.dict(os.environ, {"EXIT_CLEANUP": "off"}):
            self.go()
        self.assertEqual(rows_of(self.file), before)
        self.assertFalse((self.out / X.LOG_NAME).exists())

    def test_locked_file_is_retried_next_run_and_not_marked_done(self):
        real = os.replace

        def boom(a, b):
            if str(b).endswith("MAIL LIST.xlsx"):
                raise PermissionError("file is open in Excel")
            return real(a, b)
        with mock.patch("os.replace", boom):
            res = self.go()
        self.assertGreater(res["pending"], 0)
        self.assertIn("ravi.kumar@mastertrust.co.in", str(rows_of(self.file)["Sheet1"][1][0]))   # unchanged
        self.assertTrue(any(r[6] == "PENDING" for r in self.report()))
        res2 = self.go()                                                                      # next run: file free again
        self.assertEqual(res2["pending"], 0)
        self.assertNotIn("ravi.kumar", str(rows_of(self.file)["Sheet1"][1][0]))

    def test_done_values_are_not_searched_again_but_a_new_mobile_is(self):
        self.go()
        n = len(self.report())
        self.go()
        self.assertEqual(len(self.report()), n)                          # nothing new to do
        self.go([dict(EMP, mobile="9419786271")])                        # HR gave a (different) mobile later
        rep = self.report()
        self.assertGreater(len(rep), n)
        self.assertIsNone(rows_of(self.file)["CONTACT_AP Details"][2][2])

    def test_login_email_is_never_removed(self):
        res = self.go(protect_emails=["Ravi.Kumar@mastertrust.co.in"])
        self.assertIn("ravi.kumar@mastertrust.co.in", str(rows_of(self.file)["Sheet1"][1][0]))
        self.assertTrue(any("login" in w for w in self.warns))
        self.assertEqual(res["removed"] >= 0, True)

    def test_console_places_protected_and_removed(self):
        items = [{"id": "env|.env|MS15_EMAIL_TO", "source": "env", "file": ".env", "key": "MS15_EMAIL_TO", "where": "Margin card",
                  "field": "recipients", "count": 1, "preview": "ravi.kumar@mastertrust.co.in"},
                 {"id": "env|.env|SMTP_USER", "source": "env", "file": ".env", "key": "SMTP_USER", "where": "Mail",
                  "field": "user", "count": 1, "preview": "ravi.kumar@mastertrust.co.in"}]
        with mock.patch("core.contact_replace.scan", side_effect=lambda k, v: items if k == "email" else []), \
                mock.patch("core.contact_replace.replace", return_value={"skipped": []}) as rep:
            self.go()
        self.assertEqual(rep.call_args[0][5], X.USER)
        self.assertEqual(rep.call_args[0][4], ["env|.env|MS15_EMAIL_TO"])          # the SMTP_USER setting is left alone
        rows = self.report()
        self.assertTrue(any(r[6] == "FOUND - NOT removed" for r in rows))
        self.assertTrue(any(r[6] == "Removed" and "Margin card" in r[5] and "EMPTY" in str(r[7]) for r in rows))

    def test_never_raises(self):
        with mock.patch("core.contact_replace.scan", side_effect=RuntimeError("boom")):
            res = self.go()                                                # console search fails: recorded as pending
        self.assertGreater(res["pending"], 0)
        with mock.patch.object(X, "master_files", side_effect=RuntimeError("boom")):
            self.go()                                                      # whole run fails: swallowed

    def test_employees_from_state_window_and_mobile_from_replies(self):
        state = {"sent": {
            "A": {"name": "A", "emp_code": "M1", "sent_at": "2026-12-01 10:00:00",
                  "record": {"E-mail id": "a@x.com", "Mobile No.": ""}},
            "B": {"name": "B", "emp_code": "M2", "sent_at": "2026-09-01 10:00:00", "record": {"E-mail id": "b@x.com"}}}}
        out = X.employees_from_state(state, {"M1": "9876543210"}, now=NOW)
        self.assertEqual([e["emp_id"] for e in out], ["M1"])                # B is older than 30 days
        self.assertEqual(out[0]["mobile"], "9876543210")


if __name__ == "__main__":
    unittest.main()
