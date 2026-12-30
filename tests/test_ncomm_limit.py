"""NSE COMM LIMIT FILE (core/ncomm_limit.py): the NCOMM_DEPOSIT_FILE.txt build, the CO file borrow, the full run, the hooks."""
import datetime as dt
from pathlib import Path

import pytest

from core import ncomm_limit as N

CO = """CM code,TM/CP code,Client Code,Minimum Margins (a),Cash allocated (b),Cash-others (c),Non-cash Securities (d),Short allocation Max [a-(b+c+d), 0]
M50154,06436,6NBB2183,0,123383.86,0,0,0
M50154,06436,8HAA2288,0,2.98,0,0,0
M50154,06436,9VJ05,0,0,0,88.21,0
M50154,06436,7MAA3081,0,1232041.61,0,0,0
M50154,06436,6HDD90,0,61820,0,0,0
M50154,06436,6HDD90,0,10,5,5,0
M50154,06436,01292,0,999,0,0,0
M50154,06436,ZERO1,0,0,0,0,0
"""
ACTIVE = """ACCOUNTID,EX_ID,ACTIVE_DATE,TRADE_ALLOW,PERMIT_TO_TRADE,LAST_TRADE_DATE
18A1058,NSE,2023-10-31 00:00:00,Y,Y,2026-10-27 00:00:00
6NBB2183,NSE,2026-05-06 00:00:00,Y,Y,2026-12-21 00:00:00
18A1058,NSE,2023-10-31 00:00:00,Y,Y,2026-10-27 00:00:00
01292,NSE,2023-10-31 00:00:00,Y,Y,2026-10-27 00:00:00
"""


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("NCOMM_DIR", str(tmp_path / "ncomm"))
    monkeypatch.setenv("NCOMM_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setattr(N, "_today", lambda: dt.date(2026, 12, 29))          # a Tuesday -> previous day = Monday 28
    (tmp_path / "ncomm").mkdir()
    return tmp_path / "ncomm"


def put(folder, co=True, active=True):
    if co:
        (folder / "CO_ClientLevelCollaterals_29122026114303.csv").write_text(CO, encoding="utf-8")
    if active:
        (folder / "NSECOM_3MONTH_ACTIVE_DETAILS_28122026.csv").write_text(ACTIVE, encoding="utf-8")


def test_build_file_content(folder):
    put(folder)
    res = N.build(folder)
    lines = (folder / "NCOMM_DEPOSIT_FILE.txt").read_text(encoding="utf-8").splitlines()
    tail = "0|||||0||||0||COMMODITY_EXP|no"
    assert lines[0] == "RMS LIMITS"
    assert lines[1:] == [
        f"6NBB2183|NCOMM|||123383.86|{tail}",
        f"8HAA2288|NCOMM|||2.98|{tail}",
        f"9VJ05|NCOMM|||88.21|{tail}",
        f"7MAA3081|NCOMM|||1232041.61|{tail}",
        f"6HDD90|NCOMM|||61840|{tail}",            # 61820 + (10+5+5), same client summed
        f"ZERO1|NCOMM|||0|{tail}",
        f"18A1058|NCOMM|||0|{tail}",               # active, not in CO -> 0; duplicate row ignored
    ]
    assert res["count"] == 7 and res["excluded"] == 2 and res["with_collateral"] == 5 and res["added_from_active"] == 1


def test_co_file_name_variants_and_dates(folder):
    assert N.find_co_file(folder) is None
    (folder / "CO_ClientLevelCollaterals_29122026.csv").write_text("x")
    (folder / "CO_ClientLevelCollaterals_28122026114303.csv").write_text("x")          # yesterday's: never taken
    assert N.find_co_file(folder).name == "CO_ClientLevelCollaterals_29122026.csv"
    assert N.candidate_dates_for(dt.date(2026, 12, 28)) == [dt.date(2026, 12, 27), dt.date(2026, 12, 26), dt.date(2026, 12, 25)]


def test_borrow_co_from_another_process_folder(folder, tmp_path, monkeypatch):
    ctcl = tmp_path / "ctcl"
    ctcl.mkdir()
    (ctcl / "CO_ClientLevelCollaterals_29122026114303.csv").write_text(CO)
    monkeypatch.setenv("CTCL_NMASS_FOLDER", str(ctcl))
    monkeypatch.setenv("CLI_FOLDER", str(tmp_path / "nothing"))
    r = N.step_co(folder)
    assert r["ok"] and "taken from" in r["msg"]
    assert (folder / "CO_ClientLevelCollaterals_29122026114303.csv").is_file()
    assert N.step_co(folder)["skipped"]


def test_missing_input_stops_the_build(folder):
    put(folder, co=True, active=False)
    with pytest.raises(RuntimeError):
        N.build(folder)


def test_full_run_mail_ftp_backup(folder, monkeypatch, tmp_path):
    put(folder)
    sent, alerts = [], []
    from core import mcx_cash_report as R
    monkeypatch.setattr(R, "send_mail", lambda to, cc, subj, body, att, log=None: sent.append((subj, att)))
    monkeypatch.setattr(N, "upload_to_kambala_ftp", lambda p: True)
    monkeypatch.setattr(N, "send_alert", lambda h, d: alerts.append(h) or {"sent": True})
    monkeypatch.setattr(N, "hook_ncdex", lambda: False)
    r = N.run("manual", "tester")
    assert r["ok"] and r["rows"] == 7 and not alerts
    assert sent and sent[0][0] == "NSE COMM RMS Limits File" and sent[0][1].endswith("NCOMM_DEPOSIT_FILE.txt")
    day = N.backup_root() / "29-12-2026"
    assert (day / "NCOMM_DEPOSIT_FILE.txt").is_file() and (day / "CO_ClientLevelCollaterals_29122026114303.csv").is_file()
    assert not (folder / "NCOMM_DEPOSIT_FILE.txt").exists()                      # working copy cleaned
    assert N.status()["status"] == "done" and N.needs_password()


def test_failed_run_sends_alert(folder, monkeypatch):
    alerts = []
    monkeypatch.setattr(N, "send_alert", lambda h, d: alerts.append((h, d)) or {"sent": True})
    monkeypatch.setitem(N.STEPS, "co", lambda base: {"ok": False, "msg": "no CO"})
    monkeypatch.setitem(N.STEPS, "active", lambda base: {"ok": True, "msg": "ok"})
    r = N.run("manual", "tester")
    assert not r["ok"] and alerts and "no CO" in alerts[0][1]
    assert N.status()["status"] == "failed"


def test_hook_follows_ncdex_once_a_day(folder, monkeypatch):
    started = []
    monkeypatch.setattr(N, "run", lambda trigger, by="": started.append((trigger, by)) or {"ok": True})
    N.save_settings({"delay_s": 0})
    assert N.hook_ncdex() is True
    import time
    time.sleep(0.3)
    assert started and started[0][0] == "probable" and "NCDEX COMM LIMIT" in started[0][1]
    assert N.hook_ncdex() is False                                               # already tried today


def test_ncdex_run_triggers_ncomm_hook(monkeypatch, tmp_path):
    from core import ncdex_comm_limit as D
    monkeypatch.setenv("NCDEX_COMM_DIR", str(tmp_path / "ncdex"))
    monkeypatch.setenv("NCDEX_COMM_LOG_DIR", str(tmp_path / "ncdexlogs"))
    calls = []
    monkeypatch.setattr(N, "hook_ncdex", lambda: calls.append(1) or False)
    monkeypatch.setitem(D.STEPS, "clientnet", lambda base: {"ok": False, "msg": "x"})
    monkeypatch.setitem(D.STEPS, "active", lambda base: {"ok": False, "msg": "x"})
    monkeypatch.setattr(D, "send_alert", lambda h, d: {"sent": False})
    D.run("manual", "t")
    assert calls == [1]


def test_a_locked_state_file_does_not_stop_a_step(folder, monkeypatch):
    """30-12-2026: a status poll had state.json open, the CO step died without a word and the run blamed a missing file."""
    import os
    import pathlib
    real, n = os.replace, {"x": 0}

    def busy(a, b, *k, **kw):
        if str(b).endswith("state.json"):
            n["x"] += 1
            if n["x"] in (2, 3):
                raise PermissionError(5, "Access is denied")
        return real(a, b, *k, **kw)
    monkeypatch.setattr(os, "replace", busy)
    monkeypatch.setattr(pathlib.Path, "replace", lambda self, target: busy(self, target))
    called = []
    monkeypatch.setitem(N.STEPS, "co", lambda base: called.append("co") or {"ok": False, "msg": "login problem"})
    monkeypatch.setitem(N.STEPS, "active", lambda base: {"ok": True, "msg": "ok"})
    r = N.run("manual", "t", alert=lambda *a: {"sent": True})
    assert called == ["co"] and "login problem" in r["error"]


def test_a_step_that_crashes_is_reported(folder, monkeypatch):
    def boom(name, base, have_lock=False):
        if name == "co":
            raise OSError("disk")
        return {"ok": True, "msg": "ok"}
    monkeypatch.setattr(N, "_do_step", boom)
    r = N.run("manual", "t", alert=lambda *a: {"sent": True})
    assert "CO collaterals" in r["error"] and "disk" in r["error"]
