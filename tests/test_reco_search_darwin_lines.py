"""Reconciliation Search Result step text + column check, and Darwinbox plain-text S/F lines.

    python -m unittest tests.test_reco_search_darwin_lines -v
"""
import tempfile
import unittest
from pathlib import Path

from core.pipelines import reconciliation as R
from core.scheduler import darwin_lib as D


class SearchPhases(unittest.TestCase):
    def test_steps_follow_the_downloader_output(self):
        self.assertEqual(R.search_phase("Opening session ...")[0], 1)
        self.assertEqual(R.search_phase("PASSWORD STEP")[0], 2)
        self.assertEqual(R.search_phase("  -> RSA code check ...")[0], 3)
        self.assertEqual(R.search_phase("FINAL LOGIN")[0], 4)
        self.assertEqual(R.search_phase("  -> RSK136 search (rows per page 6000) ...")[0], 5)
        self.assertIn("3700 rows", R.search_phase("  got 3700 rows (portal total 3700) in 40s")[1])
        self.assertEqual(R.search_phase("  parsed 3700 rows, 10 columns - writing the Excel file")[0], 6)
        self.assertEqual(R.search_phase("🔐 Token required — enter RSA SecurID token")[0], 3)
        self.assertIsNone(R.search_phase("something unrelated"))

    def test_missing_columns(self):
        import pandas as pd
        d = Path(tempfile.mkdtemp())
        ok = d / "a.xlsx"
        pd.DataFrame([list(R.SEARCH_NEEDED_COLUMNS), ["1"] * 6]).to_excel(ok, header=False, index=False)
        self.assertEqual(R.search_missing_columns(ok), [])
        bad = d / "b.xlsx"
        pd.DataFrame([["UCC Code", "Quantity"], ["1", "2"]]).to_excel(bad, header=False, index=False)
        self.assertIn("Haircut/Var", R.search_missing_columns(bad))


class AmountLines(unittest.TestCase):
    SENT = {"M0214667": {"name": "A"}, "M0214604": {"name": "B"}}

    def test_jagesh_plain_lines(self):
        txt = ("s/f amount is given below\n8BAA2293 – 1710.43 (M0214667)\n8BAA2311 - 3738.31 (M0214667)\n"
               "6KAA3341 – 81.24 (M0214604)")
        self.assertEqual(D.parse_amount_lines(txt, self.SENT),
                         {"M0214667": "8BAA2293 - 1710.43, 8BAA2311 - 3738.31", "M0214604": "6KAA3341 - 81.24"})

    def test_lines_without_a_known_employee_are_ignored(self):
        self.assertEqual(D.parse_amount_lines("8BAA2293 - 10 (M9999999)\n8BAA2293 - 10", self.SENT), {})



class ActPrevDay(unittest.TestCase):
    """Jagesh replied on an earlier day: his figure is also checked against the risk report of that day."""
    from datetime import date as _d
    CAND = {"key": "M0214604", "v": {"name": "Milan"}, "j_date": _d(2026, 12, 7),
            "cells": {"Manohar": "NA", "Jagesh": "6KAA3341 - 81.24", "Anuj": "Terminal Id Is Not Allotted"}}

    @staticmethod
    def rep(code, val):
        return {code: [{"shortfall": str(val), "comp": "", "name": "X"}]}

    def test_matches_the_reply_day_report(self):
        from datetime import date
        plan = D.make_plan(self.CAND, self.rep("6KAA3341", "4217.55"),
                           {"date": date(2026, 12, 7), "data": self.rep("6KAA3341", "-81.24")})
        self.assertEqual(plan["status"], "READY")
        self.assertEqual(plan["total_str"], D.fmt_amt(D.Decimal("81.24")))
        self.assertTrue(any("accepted" in n for n in plan["notes"]))

    def test_neither_report_matches_blocks(self):
        from datetime import date
        cand = dict(self.CAND, cells=dict(self.CAND["cells"], Jagesh="6KAA3341 - 700"))
        plan = D.make_plan(cand, self.rep("6KAA3341", "-500"),
                           {"date": date(2026, 12, 7), "data": self.rep("6KAA3341", "-900")})
        self.assertEqual(plan["status"], "BLOCKED")
        self.assertIn("risk report of 07-12-2026", plan["problems"][0])
        self.assertIn("risk report of today", plan["problems"][0])

    def test_same_day_reply_uses_today_only(self):
        plan = D.make_plan(self.CAND, self.rep("6KAA3341", "-81.24"))
        self.assertEqual(plan["status"], "READY")
        cand = dict(self.CAND, cells=dict(self.CAND["cells"], Jagesh="6KAA3341 - 300"))
        plan = D.make_plan(cand, self.rep("6KAA3341", "4217.55"))
        self.assertEqual(plan["status"], "BLOCKED")

    def test_small_gap_risk_report_is_final(self):
        from datetime import date
        prev = {"date": date(2026, 12, 7), "data": self.rep("6KAA3341", "5209.16")}      # Milan's real figures
        plan = D.make_plan(self.CAND, self.rep("6KAA3341", "4217.55"), prev)
        self.assertEqual(plan["status"], "READY")
        self.assertEqual(plan["total"], 0)                                   # the risk report (no shortfall) is final
        self.assertIn("S/F amount 6KAA3341 81.24 as received from Jagesh but risk report has 0, Terminal", plan["remarks"])
        self.assertTrue(any("RISK REPORT is taken as final" in n for n in plan["notes"]))

    def test_gap_over_the_cap_still_blocks(self):
        from datetime import date
        cand = dict(self.CAND, cells=dict(self.CAND["cells"], Jagesh="6KAA3341 - 150.00"))
        plan = D.make_plan(cand, self.rep("6KAA3341", "4217.55"),
                           {"date": date(2026, 12, 7), "data": self.rep("6KAA3341", "5209.16")})
        self.assertEqual(plan["status"], "BLOCKED")
        self.assertIn("more than 100 rupees", plan["problems"][0])

    def test_cap_counts_the_report_amount_when_it_shows_a_shortfall(self):
        cand = dict(self.CAND, cells=dict(self.CAND["cells"], Jagesh="6KAA3341 - 150.00"))
        plan = D.make_plan(cand, self.rep("6KAA3341", "-200"))               # gap 50 -> report (200) is final
        self.assertEqual(plan["status"], "READY")
        self.assertEqual(plan["total_str"], D.fmt_amt(D.Decimal("200")))
        self.assertIn("6KAA3341 150 as received from Jagesh but risk report has 200", plan["remarks"])

    def test_finds_the_report_of_an_earlier_day(self):
        import os
        from datetime import date
        d = Path(tempfile.mkdtemp())
        (d / "RISK_REPORT_07122026.csv").write_text("ACCOUNTID,ShortFall\n", encoding="utf-8")
        old = os.environ.get("SA_COMMON_DIR")
        os.environ["SA_COMMON_DIR"] = str(d)
        try:
            self.assertEqual(D.risk_file_for(date(2026, 12, 7))[1], date(2026, 12, 7))
            self.assertEqual(D.risk_file_for(date(2026, 12, 8), 4)[1], date(2026, 12, 7))
            self.assertIsNone(D.risk_file_for(date(2026, 12, 8)))
        finally:
            if old is None:
                os.environ.pop("SA_COMMON_DIR", None)
            else:
                os.environ["SA_COMMON_DIR"] = old


if __name__ == "__main__":
    unittest.main()
