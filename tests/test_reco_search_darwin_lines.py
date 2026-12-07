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


if __name__ == "__main__":
    unittest.main()
