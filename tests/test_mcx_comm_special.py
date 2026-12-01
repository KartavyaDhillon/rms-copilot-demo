"""MCX COMM LIMIT - special DEPOSIT CTCL clients, forced NOVAL_EXP list, CTCL wait, Test button."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import mcx_comm_limit as M


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mcxcomm_t_"))
        self._env = mock.patch.dict(os.environ, {"MCX_COMM_DIR": str(self.tmp / "work")})
        self._env.start()
        M._ACTIVE["cancel"] = False
        M._ACTIVE["run_id"] = None

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class Settings(Base):
    def test_defaults_are_the_old_script_lists(self):
        s = M.get_settings()
        self.assertEqual(M.special_ctcl_set(), {"SN120", "SN337"})
        self.assertEqual(M.force_com_bas_set(), {"9VJ01", "9DM99", "9VJ05", "9VJ99", "8LAA2121", "8LAA2152"})
        self.assertEqual(s["test_to"], "kartavya.dhillon@mastertrust.co.in")

    def test_parse_codes(self):
        self.assertEqual(M.parse_codes("sn120, sn337;SN120\n  ab-1 "), ["SN120", "SN337", "AB-1"])
        self.assertEqual(M.parse_codes(""), [])
        with self.assertRaises(ValueError):
            M.parse_codes("SN120, bad code!")

    def test_save_and_blank_means_nobody(self):
        M.save_settings({"special_ctcl": "sn120 , xy9", "force_com_bas": "", "ctcl_wait_min": 5, "test_to": "a@b.com; c@d.com"})
        self.assertEqual(M.special_ctcl_set(), {"SN120", "XY9"})
        self.assertEqual(M.force_com_bas_set(), set())
        self.assertEqual(M.get_settings()["ctcl_wait_min"], 5)
        self.assertEqual(M.get_settings()["test_to"], "a@b.com, c@d.com")

    def test_bad_entries_are_refused_with_the_field_name(self):
        with self.assertRaises(ValueError) as c:
            M.save_settings({"special_ctcl": "SN120, @@"})
        self.assertIn("Special DEPOSIT CTCL", str(c.exception))
        with self.assertRaises(ValueError):
            M.save_settings({"test_to": "not an address"})


class CtclFile(Base):
    def _xlsx(self, rows, header_row=0):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        for _ in range(header_row):
            ws.append(["title"])
        ws.append(["Zone", "ACCOUNTID", "DEPOSIT NMASS", "DEPOSIT CTCL"])
        for r in rows:
            ws.append(r)
        p = self.tmp / "FULL_FILE_CTCL_VS_NMASS_01.xlsx"
        wb.save(p)
        return p

    def test_reads_only_the_wanted_accounts_and_leaves_the_original_alone(self):
        p = self._xlsx([["Z", "sn120 ", "1", "100562642.17"], ["Z", "AB1", "1", "5"], ["Z", "SN337", "1", "1,172,066.50"]])
        before = p.stat().st_mtime
        got = M.read_ctcl_deposits(p, {"SN120", "SN337", "NOPE"})
        self.assertEqual(got, {"SN120": 100562642.17, "SN337": 1172066.50})
        self.assertEqual(p.stat().st_mtime, before)          # not touched
        self.assertTrue(p.exists())

    def test_header_may_be_a_few_rows_down(self):
        p = self._xlsx([["Z", "SN120", "1", "7"]], header_row=2)
        self.assertEqual(M.read_ctcl_deposits(p, {"SN120"}), {"SN120": 7.0})

    def test_missing_column_is_a_clear_error(self):
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.append(["A", "B"])
        p = self.tmp / "x.xlsx"
        wb.save(p)
        with self.assertRaises(RuntimeError) as c:
            M.read_ctcl_deposits(p, {"SN120"})
        self.assertIn("DEPOSIT CTCL", str(c.exception))

    def test_wait_times_out_with_a_plain_message(self):
        with mock.patch.object(M, "ctcl_run1_path", return_value=None):
            with self.assertRaises(RuntimeError) as c:
                M.wait_ctcl_file(0)
        self.assertIn("not ready within 0 minutes", str(c.exception))

    def test_wait_returns_as_soon_as_the_file_is_ready(self):
        seq = [None, None, self.tmp / "f.xlsx"]
        with mock.patch.object(M, "ctcl_run1_path", side_effect=lambda: seq.pop(0)), mock.patch.object(M, "CTCL_POLL_S", 0):
            self.assertEqual(M.wait_ctcl_file(5), self.tmp / "f.xlsx")

    def test_stop_ends_the_wait(self):
        M._ACTIVE["cancel"] = True
        with mock.patch.object(M, "ctcl_run1_path", return_value=None):
            with self.assertRaises(M.Cancelled):
                M.wait_ctcl_file(5)

    def test_no_special_clients_means_no_waiting(self):
        M.save_settings({"special_ctcl": ""})
        r = M.step_ctcl(self.tmp)
        self.assertTrue(r["ok"] and r["skipped"])


class Run(Base):
    """The whole run with every download / calculation stubbed: only the CTCL hand-over is under test."""

    def _run(self, ctcl_result):
        seen = {}

        def calc(base, deposits=None, special=None, **k):
            seen["deposits"], seen["special"] = deposits, set(special or ())
            return {"rows": 3, "txt": str(self.tmp / "t.txt"), "kamb": 3, "eligible": 4, "overrides": []}
        ok = lambda b: {"ok": True, "msg": "x"}                                    # noqa: E731
        steps = {k: ok for k in M.STEPS}
        steps["ctcl"] = lambda b: ctcl_result
        alerts = []
        with mock.patch.dict(M.STEPS, steps), mock.patch.object(M, "calculate", calc), \
                mock.patch.object(M, "pre_run_check", lambda b: {}), mock.patch.object(M, "send_email", lambda p: None), \
                mock.patch.object(M, "upload_to_kambala_ftp", lambda p: True), \
                mock.patch.object(M, "backup_and_cleanup", lambda b: self.tmp):
            res = M.run("manual", "t", alert=lambda h, d: alerts.append((h, d)) or {"sent": True})
        return res, seen, alerts

    def test_deposits_reach_the_calculation(self):
        res, seen, alerts = self._run({"ok": True, "msg": "ok", "deposits": {"SN120": 5.0}})
        self.assertTrue(res["ok"])
        self.assertEqual(seen["deposits"], {"SN120": 5.0})
        self.assertEqual(seen["special"], {"SN120", "SN337"})
        self.assertEqual(alerts, [])

    def test_ctcl_file_never_ready_still_sends_the_file_but_alerts(self):
        res, seen, alerts = self._run({"ok": False, "msg": "FULL_FILE_CTCL_VS_NMASS_01.xlsx was not ready within 90 minutes"})
        self.assertTrue(res["ok"])
        self.assertIsNone(seen["deposits"])
        self.assertEqual(seen["special"], set())             # nobody overridden
        self.assertTrue(any("NOT set from DEPOSIT CTCL" in h for h, d in alerts))
        self.assertIn("not ready", M.read_state()["override_problem"])


class TestButton(Base):
    def test_busy_while_a_real_run_goes(self):
        with mock.patch.object(M, "is_running", return_value=True):
            with self.assertRaises(M.Busy):
                M.request_test("x")

    def test_failed_test_reports_and_changes_nothing(self):
        before = M.read_state()
        with mock.patch.object(M, "_stage_for_test", lambda b, s: None):
            r = M.run_test("x")                              # no input files -> pre-run check fails
        self.assertEqual(r["status"], "failed")
        self.assertIn("Missing files", r["error"])
        self.assertEqual(M.read_state(), before)             # today's state untouched
        self.assertEqual(M.test_info()["status"], "failed")


if __name__ == "__main__":
    unittest.main()
