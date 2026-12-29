"""PROFIT LOSS DERIVATIVE (core/pl_derivative.py): store, trade-date-or-file-date search, e-mail only, password, timer."""
import datetime as dt

import pytest

from core import pl_derivative as P

HEAD = "Zone,Region,Branch,SubBranch,TRADEDATE,ACCOUNTID,FNO_PL_CUMULATIVE,FNO_CURRENT_YEAR_PL,FNO_PL_DIFF,FNO_PL_MONTH,TOT_PL_CUMULATIVE\n"


def day_csv(trade, rows):
    return HEAD + "".join(f"ZO,ROO,B,S,{trade},{c},{v},1,2,3,{v}\n" for c, v in rows)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("PLD_DIR", str(tmp_path / "pld"))
    monkeypatch.setenv("PLD_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("PLD_FILE_PASSWORD", "secret1")
    s = P.store_dir()
    (s / "FNO_CALLING_28122026.csv").write_text(day_csv("24-12-2026", [("9GF02", 100), ("SN154", 5)]))
    (s / "FNO_CALLING_29122026.csv").write_text(day_csv("28-12-2026", [("9GF02", 200), ("9LD150", -7)]))
    (s / "FNO_CALLING_30122026.csv").write_text(day_csv("29-12-2026", [("9GF02", 300)]))
    return s


def test_trade_date_or_file_date_both_count(store):
    d = dt.date(2026, 12, 28)
    df, n = P.collect(["9GF02"], d, d)
    # 28-12 as TRADEDATE (file of 29-12) AND 28-12 as file date (file of 28-12, trade date 24-12): both are returned
    assert sorted(df["FILE_DATE"]) == ["28-12-2026", "29-12-2026"]
    assert list(df.columns)[:2] == ["FILE_DATE", "Zone"]
    df2, _ = P.collect(["9GF02", "9LD150"], dt.date(2026, 12, 29), dt.date(2026, 12, 29))
    assert sorted(zip(df2["FILE_DATE"], df2["ACCOUNTID"])) == [("29-12-2026", "9GF02"), ("29-12-2026", "9LD150"), ("30-12-2026", "9GF02")]
    assert df2["TOT_PL_CUMULATIVE"].dtype.kind == "f" or df2["TOT_PL_CUMULATIVE"].dtype.kind == "i"


def test_parse_clients_and_limits():
    assert P.parse_clients(" 9gf02, sn154;9GF02\n x ") == ["9GF02", "SN154", "X"]
    with pytest.raises(ValueError):
        P.request_search("", "2026-12-28", "2026-12-28", my_email="a@mastertrust.co.in")
    with pytest.raises(ValueError):
        P.request_search("A", "2025-01-01", "2026-12-28", my_email="a@mastertrust.co.in")


def test_address_rules(store):
    assert P.check_address("x@mastertrust.co.in")
    with pytest.raises(ValueError):
        P.check_address("x@gmail.com")
    with pytest.raises(ValueError):
        P.check_address("not-an-address")


def test_no_password_means_nothing_is_sent(store, monkeypatch):
    monkeypatch.delenv("PLD_FILE_PASSWORD")
    with pytest.raises(ValueError):
        P.request_search("9GF02", "2026-12-28", "2026-12-28", my_email="a@mastertrust.co.in")


def test_search_mails_protected_file_and_returns_no_rows(store, monkeypatch):
    from core import mcx_cash_report as R
    protected, sent = [], []
    monkeypatch.setattr(R, "protect", lambda path, pw, log=print: protected.append((path, pw)) or "x")
    monkeypatch.setattr(R, "send_mail", lambda to, cc, subj, body, att, log=None: sent.append((to, cc, subj, body, att)))
    r = P.request_search("9GF02, 9LD150", "2026-12-28", "2026-12-29", my_email="me@mastertrust.co.in", by="Tester (E1)", background=False)
    assert r == {"ok": True}
    assert protected and protected[0][1] == "secret1"
    to, cc, subj, body, att = sent[0]
    assert to == ["me@mastertrust.co.in"] and cc == [] and att.endswith(".xlsx")
    assert "9GF02" not in body and "200" not in body                                  # the mail body carries no data
    rec = P.recent_requests()[0]
    assert rec["status"] == "sent" and rec["by"] == "Tester (E1)" and "codes" not in rec and rec["rows"] >= 3
    assert not list((P.root() / "_tmp").glob("*.xlsx"))                              # the working file is deleted


def test_protect_failure_sends_nothing(store, monkeypatch):
    from core import mcx_cash_report as R
    monkeypatch.setattr(R, "protect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cannot password-protect")))
    sent = []
    monkeypatch.setattr(R, "send_mail", lambda *a, **k: sent.append(1))
    res = P.run_search(["9GF02"], dt.date(2026, 12, 28), dt.date(2026, 12, 28), "me@mastertrust.co.in", by="T")
    assert not res["ok"] and not sent and P.recent_requests()[0]["status"] == "failed"


def test_no_rows_no_mail(store, monkeypatch):
    from core import mcx_cash_report as R
    sent = []
    monkeypatch.setattr(R, "send_mail", lambda *a, **k: sent.append(1))
    res = P.run_search(["NOBODY"], dt.date(2026, 12, 28), dt.date(2026, 12, 29), "me@mastertrust.co.in", by="T")
    assert not res["ok"] and res["rows"] == 0 and not sent


def test_status_never_contains_data(store):
    import json
    blob = json.dumps(P.status())
    assert "9GF02" not in blob and "542785" not in blob
    assert P.list_days()[0]["name"] == "FNO_CALLING_30122026.csv"


def test_upload_rules(store):
    with pytest.raises(ValueError):
        P.accept_upload("other.csv", b"x")
    with pytest.raises(ValueError):
        P.accept_upload("FNO_CALLING_31122026.csv", b"a,b\n1,2\n")
    r = P.accept_upload("FNO_CALLING_31122026.csv", day_csv("30-12-2026", [("A", 1)]).encode())
    assert r["ok"] and P.have_day(dt.date(2026, 12, 31))


def test_timer_waits_for_1030_then_fetches_until_stored(store, monkeypatch):
    monkeypatch.setattr(P, "_trading_day", lambda d: True)
    calls = []

    def fetcher():
        calls.append(1)
        return {"ok": False, "msg": "not on the FTP yet"}
    day = dt.date(2026, 12, 31)
    monkeypatch.setattr(P, "_today", lambda: day)
    P.tick(dt.datetime.combine(day, dt.time(10, 29)), fetcher=fetcher)
    assert not calls
    P.tick(dt.datetime.combine(day, dt.time(10, 31)), fetcher=fetcher)
    assert len(calls) == 1
    P.tick(dt.datetime.combine(day, dt.time(10, 33)), fetcher=fetcher)       # 5-minute gap not over yet
    assert len(calls) == 1
    P.tick(dt.datetime.combine(day, dt.time(10, 37)), fetcher=fetcher)
    assert len(calls) == 2
    (P.store_dir() / "FNO_CALLING_31122026.csv").write_text(day_csv("30-12-2026", [("A", 1)]))
    P.tick(dt.datetime.combine(day, dt.time(10, 45)), fetcher=fetcher)
    assert len(calls) == 2 and P.read_state()["fetch"]["done"]


def test_fetch_from_ftp(store, monkeypatch):
    from core import common_ftp as C
    day = dt.date(2026, 12, 31)
    name = P.file_name(day)

    class FakeFtp:
        def nlst(self):
            return [name]

        def quit(self):
            pass
    monkeypatch.setattr(C, "configured", lambda: True)
    monkeypatch.setattr(C, "_connect", lambda: FakeFtp())
    monkeypatch.setattr(C, "_size", lambda ftp, n: 100)
    monkeypatch.setattr(P.time, "sleep", lambda s: None)

    def fake_dl(ftp, n, part, size, progress):
        open(part, "w").write(day_csv("30-12-2026", [("A", 1)]))
        return ftp
    monkeypatch.setattr(C, "_download", fake_dl)
    r = P.fetch_today(day=day)
    assert r["ok"] and r["status"] == "downloaded" and P.have_day(day)
    assert P.fetch_today(day=day)["status"] == "present"
