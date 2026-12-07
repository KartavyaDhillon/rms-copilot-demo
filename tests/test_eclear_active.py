"""Tests for the MCX eclear ID switch (core/eclear_active.py). Uses a temp env folder; nothing real is touched.

    python -m unittest tests.test_eclear_active -v
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import eclear_active as E

KEYS = list(E.MANAGED_KEYS) + ["ECLEAR_ACTIVE", "ECLEAR_UNLOCK_HASH", "SCHED_ENV_DIR"] + \
       [f"ECLEAR_ID{n}_{f}" for n in (1, 2) for f in ("USER", "PASSWORD", "RSA_SDTID", "RSA_ZIP")]


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self._old = {k: os.environ.get(k) for k in KEYS}
        for k in KEYS:
            os.environ.pop(k, None)
        os.environ["SCHED_ENV_DIR"] = str(self.root)
        self.tok1, self.tok2 = self.root / "old.sdtid", self.root / "new.sdtid"
        self.tok1.write_text("x")
        self.tok2.write_text("y")
        # what works today
        for k in E.USER_KEYS:
            os.environ[k] = "OLDID"
        for k in E.PASS_KEYS:
            os.environ[k] = "oldpw"
        os.environ[E.RSA_SDTID_KEY] = str(self.tok1)
        self.p = mock.patch.object(E, "LOG_FILE", self.root / ".eclear_active.json")
        self.p.start()
        self.addCleanup(self.p.stop)
        self.st = mock.patch.object(E, "_tcs_state", lambda: "free")
        self.st.start()
        self.addCleanup(self.st.stop)
        self.addCleanup(self._restore)

    def _restore(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _ready_two(self):
        E.set_unlock_code("1234")
        E.save_slot(2, "1234", "NEWID", "newpw")
        E.save_tokens("1234", {"2": {"sdtid": str(self.tok2)}})

    def test_seed_copies_todays_values_into_slot_1_and_changes_nothing(self):
        d = E.describe()
        self.assertTrue(d["managed"])
        self.assertEqual(d["active"], 1)
        self.assertEqual(d["slots"]["1"]["user"], "OLDID")
        self.assertTrue(d["slots"]["1"]["password_set"])
        self.assertTrue(d["slots"]["1"]["token_found"])
        self.assertEqual(os.environ["SA_MCX_DEPOSIT_USER"], "OLDID")
        self.assertNotIn("oldpw", str(d))                              # secrets never returned

    def test_the_credentials_password_does_not_work_only_the_change_id_password(self):
        os.environ["SA_CONFIG_PASSWORD"] = "cred-pw"
        self.addCleanup(lambda: os.environ.pop("SA_CONFIG_PASSWORD", None))
        with self.assertRaises(ValueError) as c:
            E.verify("1234")                                           # nothing set yet
        self.assertIn("No Change-ID password", str(c.exception))
        E.set_unlock_code("1234")
        self.assertNotIn("1234", (self.root / ".env.local").read_text(encoding="utf-8"))   # only a hash is stored
        E.verify("1234")
        with self.assertRaises(ValueError):
            E.verify("cred-pw")
        with self.assertRaises(ValueError):
            E.set_unlock_code("5678", "nope")                          # changing it needs the current one
        E.set_unlock_code("5678", "1234")
        E.verify("5678")

    def test_switch_needs_the_change_id_password(self):
        self._ready_two()
        for bad in ("wrong", ""):
            with self.assertRaises(ValueError) as c:
                E.switch(2, bad)
            self.assertIn("Wrong password", str(c.exception))
        with self.assertRaises(ValueError):
            E.save_slot(2, "wrong", "X", "y")
        with self.assertRaises(ValueError):
            E.save_tokens("wrong", {"2": {"sdtid": str(self.tok2)}})
        self.assertEqual(E.active(), 1)

    def test_switch_copies_slot_to_all_four_groups_and_token(self):
        self._ready_two()
        d = E.switch(2, "1234", "me")
        self.assertEqual(d["active"], 2)
        for k in E.USER_KEYS:
            self.assertEqual(os.environ[k], "NEWID")
        for k in E.PASS_KEYS:
            self.assertEqual(os.environ[k], "newpw")
        self.assertEqual(os.environ[E.RSA_SDTID_KEY], str(self.tok2))
        self.assertEqual(os.environ[E.RSA_ZIP_KEY], "")
        env = (self.root / ".env").read_text(encoding="utf-8") + (self.root / ".env.local").read_text(encoding="utf-8")
        self.assertIn("ECLEAR_ACTIVE='2'", env)
        self.assertEqual(d["last"]["by"], "me")
        d = E.switch(1, "1234", "me")                                  # and back: the old values return
        self.assertEqual(os.environ["CTCL_MCX90_USER"], "OLDID")
        self.assertEqual(os.environ["RECO_MCX_PASSWORD"], "oldpw")
        self.assertEqual(os.environ[E.RSA_SDTID_KEY], str(self.tok1))

    def test_refuses_while_a_process_is_logged_in(self):
        self._ready_two()
        with mock.patch.object(E, "_tcs_state", lambda: "busy"):
            with self.assertRaises(ValueError) as c:
                E.switch(2, "1234")
        self.assertIn("logged in", str(c.exception))
        self.assertEqual(os.environ["SA_MCX_DEPOSIT_USER"], "OLDID")

    def test_refuses_a_slot_that_is_not_ready(self):
        E.set_unlock_code("1234")
        with self.assertRaises(ValueError) as c:
            E.switch(2, "1234")                                        # slot 2 empty
        self.assertIn("ID 2", str(c.exception))
        E.save_slot(2, "1234", "NEWID", "newpw")
        with self.assertRaises(ValueError):
            E.switch(2, "1234")                                        # still no token
        with self.assertRaises(ValueError):
            E.save_tokens("1234", {"2": {"sdtid": str(self.root / "missing.sdtid")}})   # a path that does not exist is refused

    def test_wrong_codes_are_rate_limited(self):
        E.set_unlock_code("1234")
        E._fails.clear()
        for _ in range(E.MAX_FAILS):
            with self.assertRaises(ValueError):
                E.check_code("bad")
        with self.assertRaises(ValueError) as c:
            E.check_code("1234")                                       # even the right one waits
        self.assertIn("Too many", str(c.exception))
        E._fails.clear()
        E.check_code("1234")

    def test_editing_the_active_slot_updates_the_groups_and_blank_keeps(self):
        E.set_unlock_code("1234")
        E.save_slot(1, "1234", "", "brandnew")
        self.assertEqual(os.environ["SA_MCX_DEPOSIT_PASSWORD"], "brandnew")
        self.assertEqual(os.environ["SA_MCX_DEPOSIT_USER"], "OLDID")   # blank user keeps
        E.save_slot(1, "1234", "", "")
        self.assertEqual(os.environ["SA_MCX_DEPOSIT_PASSWORD"], "brandnew")

    def test_other_screens_cannot_change_managed_keys(self):
        E.describe()
        kept, dropped = E.strip_managed({"SA_MCX_DEPOSIT_PASSWORD": "hack", "SA_MCX_DEPOSIT_USER": "OLDID", "OTHER": "1"})
        self.assertEqual(kept, {"OTHER": "1"})
        self.assertEqual(dropped, ["SA_MCX_DEPOSIT_PASSWORD"])        # an unchanged user is not "dropped"
        from core.scheduler import connections
        self.assertEqual(connections.update("mcx_eclear", {"password": "hack", "user_id": "x"}, "t"), [])
        self.assertEqual(os.environ["SCHED_MCX_ECLEAR_PASSWORD"], "oldpw")

    def test_not_managed_before_first_use(self):
        self.assertFalse(E.managed())
        kept, dropped = E.strip_managed({"SA_MCX_DEPOSIT_PASSWORD": "x"})
        self.assertEqual((kept, dropped), ({"SA_MCX_DEPOSIT_PASSWORD": "x"}, []))


if __name__ == "__main__":
    unittest.main()
