"""core/pl_derivative.py - PROFIT LOSS DERIVATIVE: the daily FNO_CALLING_<ddmmyyyy>.csv, stored here and answered BY E-MAIL ONLY.

    store   every day's file is kept as it came, in <console data>/PROFIT LOSS DERIVATIVE/FILES/FNO_CALLING_<ddmmyyyy>.csv
    fetch   from the back-office FTP (the folder HOLDING / RISK_REPORT come from), at 10:30 on trading days (the file lands ~10:10);
            tried every 5 minutes, one WhatsApp alert if it is still not there after ~2 hours.  Manual fetch / upload also possible.
    search  client codes (many) + from-date + to-date  ->  an .xlsx with an open-password, e-mailed to the person who asked.
            A row is taken when its TRADEDATE is in the range OR the date of the file it came from is in the range
            (the file of 29-12 holds the trade date 28-12, so a search for 28-12 finds it and a search for 29-12 finds it too).
            The sheet gets a FILE_DATE column first, then the file's own columns.

    NOBODY CAN SEE OR DOWNLOAD THE DATA IN THE CONSOLE: no route of this card returns rows or serves a stored file - the answer to a
    search is only "sent to <address>" (or a reason).  The log and the request history hold counts and dates, never P&L figures.

    password : Credentials -> "Excel password" (PLD_FILE_PASSWORD).  Empty = nothing is sent.
    send to  : the requester's own e-mail (User & Access); a typed address is accepted only inside PLD_ALLOWED_DOMAINS (default mastertrust.co.in).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
from pathlib import Path

NAME = "PROFIT LOSS DERIVATIVE"
FOLDER_NAME = "PROFIT LOSS DERIVATIVE"
PIPE = "pld"
FILE_RE = re.compile(r"^FNO_CALLING_(\d{2})(\d{2})(\d{4})\.csv$", re.I)
REPO = Path(__file__).resolve().parent.parent
MAX_CLIENTS = 500
MAX_DAYS = 400
LATE_GAP_DAYS = 10            # a row's TRADEDATE is never later than its file date and never more than this many days before it
RETRY_S = 300
MAX_TRIES = 24                # 24 x 5 min = 2 hours of trying, then ONE alert

_LOCK = threading.RLock()
_SEARCH_LOCK = threading.Lock()
_FETCH_LOCK = threading.Lock()
_TICK = {"thread": None, "stop": threading.Event()}
_LOG = []


class Busy(Exception):
    pass


# ───────────────────────────── paths / settings / state ─────────────────────────────
def root() -> Path:
    v = os.getenv("PLD_DIR", "").strip()
    if v:
        p = Path(v)
    else:
        try:
            from core.scheduler import paths
            base = paths.data_root()
        except Exception:
            base = REPO / "data"
        p = base / FOLDER_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def store_dir() -> Path:
    p = root() / "FILES"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _state_dir() -> Path:
    p = root() / "_state"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _today() -> dt.date:
    return dt.date.today()


def dstr(d: dt.date) -> str:
    return d.strftime("%d-%m-%Y")


def file_name(d: dt.date) -> str:
    return f"FNO_CALLING_{d:%d%m%Y}.csv"


def file_date(name: str):
    m = FILE_RE.match(name or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _iso(t=None) -> str:
    return (t or dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def log_dir() -> Path:
    v = os.getenv("PLD_LOG_DIR", "").strip()
    try:
        from core.pipeline_box import LOG_BASE
        p = Path(v) if v else Path(LOG_BASE) / PIPE
    except Exception:
        p = Path(v) if v else root() / "_logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log(msg: str):
    """Counts, dates and names only - never a client's figures."""
    line = f"[{dt.datetime.now():%H:%M:%S}] {msg}"
    _LOG.append(line)
    del _LOG[:-200]
    try:
        with open(log_dir() / f"{PIPE}__{dstr(_today())}.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print("[pld] " + msg, flush=True)


def get_settings() -> dict:
    d = {"auto": True, "fetch_at": "10:30", "alert_numbers": ""}
    try:
        d.update(json.loads((_state_dir() / "settings.json").read_text(encoding="utf-8")))
    except Exception:
        pass
    return d


def _hhmm(s: str, default="10:30") -> dt.time:
    try:
        h, m = str(s).strip().split(":")
        return dt.time(int(h), int(m))
    except Exception:
        h, m = default.split(":")
        return dt.time(int(h), int(m))


def save_settings(update: dict, by: str = "") -> dict:
    cur = get_settings()
    if "auto" in update:
        cur["auto"] = bool(update["auto"])
    if "fetch_at" in update:
        t = str(update["fetch_at"] or "").strip()
        if not re.fullmatch(r"\d{1,2}:\d{2}", t) or not (0 <= int(t.split(":")[0]) <= 23 and 0 <= int(t.split(":")[1]) <= 59):
            raise ValueError("the time must look like 10:30")
        cur["fetch_at"] = f"{int(t.split(':')[0]):02d}:{t.split(':')[1]}"
    if "alert_numbers" in update:
        raw = str(update["alert_numbers"] or "").strip()
        if raw:
            from core.scheduler import failure_alert
            if not failure_alert.parse_numbers(raw):
                raise ValueError("those WhatsApp numbers are not valid")
        cur["alert_numbers"] = raw
    cur["by"], cur["at"] = by, _iso()
    with _LOCK:
        (_state_dir() / "settings.json").write_text(json.dumps(cur, indent=1), encoding="utf-8")
    return cur


def read_state() -> dict:
    try:
        st = json.loads((_state_dir() / "state.json").read_text(encoding="utf-8"))
    except Exception:
        st = {}
    if st.get("date") != dstr(_today()):
        return {"date": dstr(_today()), "fetch": {"status": "", "msg": "", "tries": 0, "last": "", "done": False, "gave_up": False}}
    return st


def _update_fetch(**kw):
    with _LOCK:
        st = read_state()
        st["fetch"].update(kw)
        p = _state_dir() / "state.json"
        from core import safe_state                              # another reader holding the file for a moment must not stop the timer
        safe_state.write_json(p, st)


# ───────────────────────────── the store ─────────────────────────────
def _head_ok(path) -> bool:
    try:
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            return False
        with open(path, "rb") as fh:
            head = fh.readline(65536).decode("utf-8-sig", "replace")
        cols = {c.strip().upper() for c in head.split(",")}
        return "ACCOUNTID" in cols and "TRADEDATE" in cols
    except OSError:
        return False


def have_day(d: dt.date) -> bool:
    return _head_ok(store_dir() / file_name(d))


def list_days() -> list:
    """Names / dates / sizes only - never the content."""
    out = []
    for p in sorted(store_dir().iterdir()):
        d = file_date(p.name)
        if p.is_file() and d:
            out.append({"date": dstr(d), "iso": d.isoformat(), "name": p.name, "size": p.stat().st_size,
                        "time": dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%d-%m-%Y %H:%M"), "ok": _head_ok(p)})
    out.sort(key=lambda r: r["iso"], reverse=True)
    return out


def accept_upload(name: str, data: bytes, by="") -> dict:
    """A day's file added by hand. Only FNO_CALLING_<ddmmyyyy>.csv with the two key columns is taken."""
    name = os.path.basename(name or "")
    if not FILE_RE.match(name) or file_date(name) is None:
        raise ValueError(f"{name or 'this file'}: the name must be FNO_CALLING_<ddmmyyyy>.csv")
    if not data:
        raise ValueError(f"{name}: the file is empty")
    part = store_dir() / (name + ".part")
    part.write_bytes(data)
    if not _head_ok(part):
        part.unlink(missing_ok=True)
        raise ValueError(f"{name}: this does not look like an FNO_CALLING file (ACCOUNTID / TRADEDATE columns missing)")
    part.replace(store_dir() / file_name(file_date(name)))
    log(f"{name} stored by hand ({len(data):,} bytes) by {by or 'user'}")
    return {"ok": True, "name": name, "size": len(data)}


# ───────────────────────────── fetch (FTP) ─────────────────────────────
def fetch_today(manual: bool = False, day: dt.date = None) -> dict:
    """One try for FNO_CALLING_<ddmmyyyy>.csv from the back-office FTP (same login / folder as HOLDING and RISK_REPORT)."""
    from core import common_ftp as C
    if not _FETCH_LOCK.acquire(blocking=False):
        return {"ok": False, "status": "busy", "msg": "a fetch is already running"}
    day = day or _today()
    name = file_name(day)

    def done(ok, status, msg):
        _update_fetch(status=status, msg=msg, last=_iso())
        log(f"{name}: {msg}")
        return {"ok": ok, "status": status, "msg": msg}
    try:
        dest = store_dir() / name
        if _head_ok(dest):
            return done(True, "present", "already stored - not downloaded again")
        if not C.configured():
            return done(False, "error", "FTP is not set up (COMMON_FTP_HOST / USER / PASS in .env)")
        try:
            ftp = C._connect()
        except Exception as e:                                   # noqa: BLE001
            return done(False, "error", f"could not connect to the FTP: {type(e).__name__}: {e}")
        try:
            try:
                listing = set(ftp.nlst())
            except Exception:                                    # noqa: BLE001
                listing = set()
            if name not in listing:
                return done(False, "not on ftp", "not on the FTP yet")
            s1 = C._size(ftp, name)
            time.sleep(10)
            s2 = C._size(ftp, name)
            if s1 is not None and s2 is not None and s1 != s2:
                return done(False, "being written", f"the back office is still writing it ({s2:,} bytes)")
            part = str(dest) + ".ftp.part"
            try:
                ftp = C._download(ftp, name, part, s2, lambda m: log(f"{name}: {m}"))
                if os.path.getsize(part) == 0:
                    raise ValueError("the downloaded file is empty")
                if not _head_ok(part):
                    raise ValueError("this does not look like an FNO_CALLING file")
                os.replace(part, dest)
                return done(True, "downloaded", f"downloaded from the FTP and stored ({dest.stat().st_size / 1048576:.1f} MB)")
            except Exception as e:                               # noqa: BLE001
                try:
                    os.remove(part)
                except OSError:
                    pass
                return done(False, "error", f"download failed: {e}")
        finally:
            try:
                ftp.quit()
            except Exception:                                    # noqa: BLE001
                try:
                    ftp.close()
                except Exception:                                # noqa: BLE001
                    pass
    except Exception as e:                                       # noqa: BLE001
        return done(False, "error", f"{type(e).__name__}: {e}")
    finally:
        _FETCH_LOCK.release()


def is_fetching() -> bool:
    return _FETCH_LOCK.locked()


def request_fetch(by="") -> dict:
    if is_fetching():
        raise Busy("a fetch is already running")
    threading.Thread(target=lambda: fetch_today(manual=True), name="pld-fetch", daemon=True).start()
    log(f"fetch started by {by or 'user'}")
    return {"ok": True, "started": True}


# ───────────────────────────── alert + timer ─────────────────────────────
def send_alert(headline, detail) -> dict:
    rec = {"sent": False, "reason": ""}
    try:
        from core import mcx_comm_limit as M
        from core.scheduler import connections, failure_alert, helpers as H, paths
        raw = get_settings().get("alert_numbers") or ""
        numbers = failure_alert.parse_numbers(raw) if raw.strip() else M.alert_numbers()
        if not numbers:
            numbers = failure_alert.parse_numbers(connections.get("whatsapp").get("alert_numbers", ""))
        c = connections.get("whatsapp")
        if not numbers or not c.get("auth_token"):
            rec["reason"] = "no alert number / WhatsApp token set"
            log("WhatsApp failure alert NOT sent: " + rec["reason"])
            return rec
        now = dt.datetime.now()
        img = failure_alert.render_image(paths.sched_root() / "alerts" / f"pld_{int(time.time())}.png", process=NAME,
                                         schedule="Auto fetch", failed_at=now.strftime("%d-%b-%Y %H:%M:%S"), started="-",
                                         trigger="Auto fetch", attempt_text="final", headline=headline, detail=detail,
                                         run_id="PLD", kind="FAILED")

        class _C:
            def log(self, m):
                log(m)
        ok = []
        for num in numbers:
            try:
                H.whatsapp_send_image(img, num, f"FAILURE ALERT - {NAME}", now.strftime("%d-%m-%Y %H:%M"), _C(),
                                      template_name=(c.get("alert_template") or "").strip() or None)
                ok.append(num[-4:])
            except Exception as e:                               # noqa: BLE001
                log(f"alert to ...{num[-4:]} failed: {type(e).__name__}")
        rec.update(sent=bool(ok), reason=("sent to ..." + ", ...".join(ok)) if ok else "all sends failed")
    except Exception as e:                                       # noqa: BLE001
        rec["reason"] = f"{type(e).__name__}: {e}"
    log("WhatsApp failure alert " + rec["reason"])
    return rec


def _trading_day(d: dt.date) -> bool:
    try:
        from core.scheduler import helpers as H
        return bool(H.is_trading_day(d))
    except Exception:
        return d.weekday() < 5


def tick(now: dt.datetime = None, alert=None, fetcher=None):
    """One look at the clock (every ~30 s): from the set time on, fetch today's file every 5 minutes until it is stored."""
    now = now or dt.datetime.now()
    s = get_settings()
    if not s.get("auto") or not _trading_day(now.date()) or now.time() < _hhmm(s.get("fetch_at")):
        return
    if have_day(now.date()):
        if not read_state()["fetch"].get("done"):
            _update_fetch(done=True, status="present", msg="stored")
        return
    f = read_state()["fetch"]
    if f.get("done") or f.get("gave_up") or is_fetching():
        return
    if f.get("last") and (now - dt.datetime.strptime(f["last"], "%Y-%m-%d %H:%M:%S")).total_seconds() < RETRY_S:
        return
    n = int(f.get("tries", 0)) + 1
    _update_fetch(tries=n, last=_iso(now))
    r = (fetcher or fetch_today)()
    if r.get("ok"):
        _update_fetch(done=True)
    elif n >= MAX_TRIES:
        _update_fetch(gave_up=True)
        (alert or send_alert)(f"{NAME}: today's FNO_CALLING file is still not on the FTP.", r.get("msg", "")[:400])


def start_ticker(interval_s: int = 30):
    if _TICK["thread"] and _TICK["thread"].is_alive():
        return False
    _TICK["stop"].clear()

    def loop():
        log("timer started (daily fetch).")
        while not _TICK["stop"].wait(interval_s):
            try:
                tick()
            except Exception as e:                               # noqa: BLE001
                print(f"[pld] timer error: {type(e).__name__}: {e}", flush=True)
    th = threading.Thread(target=loop, name="pld-timer", daemon=True)
    _TICK["thread"] = th
    th.start()
    return True


# ───────────────────────────── search -> e-mail ─────────────────────────────
def parse_clients(raw) -> list:
    if isinstance(raw, (list, tuple)):
        raw = ",".join(str(x) for x in raw)
    out, seen = [], set()
    for c in re.split(r"[\s,;]+", str(raw or "")):
        c = c.strip().upper()
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def parse_date(s) -> dt.date:
    s = str(s or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError("the date is not valid")


def allowed_domains() -> list:
    return [d.strip().lower().lstrip("@") for d in re.split(r"[;,\s]+", os.getenv("PLD_ALLOWED_DOMAINS", "mastertrust.co.in")) if d.strip()]


def check_address(addr: str) -> str:
    addr = (addr or "").strip()
    if not re.fullmatch(r"[^@\s;,]+@[^@\s;,]+\.[^@\s;,]+", addr):
        raise ValueError("that e-mail address is not valid")
    if addr.rsplit("@", 1)[1].lower() not in allowed_domains():
        raise ValueError("the file can only be sent to an address of " + ", ".join("@" + d for d in allowed_domains()))
    return addr


def password_set() -> bool:
    return bool(os.getenv("PLD_FILE_PASSWORD", ""))


def _read_day(path: Path):
    import pandas as pd
    df = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]
    if "ACCOUNTID" not in df.columns or "TRADEDATE" not in df.columns:
        raise ValueError(f"{path.name}: ACCOUNTID / TRADEDATE columns missing")
    return df


def collect(clients: list, d1: dt.date, d2: dt.date):
    """Rows of the given clients whose TRADEDATE or file date is inside d1..d2. -> (DataFrame, number of files read)."""
    import pandas as pd
    want = set(clients)
    frames, nfiles = [], 0
    for p in sorted(store_dir().iterdir()):
        fd = file_date(p.name)
        if not p.is_file() or fd is None or fd < d1 or fd > d2 + dt.timedelta(days=LATE_GAP_DAYS):
            continue
        if not _head_ok(p):
            continue
        df = _read_day(p)
        nfiles += 1
        df = df[df["ACCOUNTID"].astype(str).str.strip().str.upper().isin(want)].copy()
        if df.empty:
            continue
        td = pd.to_datetime(df["TRADEDATE"], format="%d-%m-%Y", errors="coerce")
        if td.isna().any():
            td = td.fillna(pd.to_datetime(df["TRADEDATE"], dayfirst=True, errors="coerce"))
        in_trade = (td.dt.date >= d1) & (td.dt.date <= d2)
        in_file = d1 <= fd <= d2
        df = df[in_trade | in_file].copy()
        if df.empty:
            continue
        df.insert(0, "FILE_DATE", dstr(fd))
        df["_td"] = td[df.index]
        df["_fd"] = fd
        frames.append(df)
    if not frames:
        return pd.DataFrame(), nfiles
    out = pd.concat(frames, ignore_index=True)
    out = out.sort_values(["_td", "ACCOUNTID", "_fd"], kind="stable").drop(columns=["_td", "_fd"]).reset_index(drop=True)
    skip = {"FILE_DATE", "Zone", "Region", "Branch", "SubBranch", "TRADEDATE", "ACCOUNTID"}
    for c in out.columns:
        if c not in skip:
            out[c] = pd.to_numeric(out[c], errors="coerce")
    return out, nfiles


def _audit(entry: dict):
    with _LOCK:
        p = _state_dir() / "requests.json"
        try:
            rows = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            rows = []
        rows.append(entry)
        p.write_text(json.dumps(rows[-300:], indent=1), encoding="utf-8")


def recent_requests(limit=15) -> list:
    """Who asked, when, how many clients, which range, how many rows, sent to whom - NEVER the codes or the figures."""
    try:
        rows = json.loads((_state_dir() / "requests.json").read_text(encoding="utf-8"))
    except Exception:
        rows = []
    keep = ("at", "by", "to", "clients", "from", "to_date", "rows", "status", "msg")
    return [{k: r.get(k, "") for k in keep} for r in rows[-limit:]][::-1]


def mail_body(n_clients: int, d1, d2, rows: int) -> str:
    return ("<html><body style='font-family:Calibri,Arial,sans-serif;font-size:14px'>Dear Sir / Madam,<br><br>"
            f"Please find attached the Profit &amp; Loss (Derivative) data you asked for.<br><br>"
            f"Period: {dstr(d1)} to {dstr(d2)} (trade date or file date)<br>Clients asked for: {n_clients}<br>Rows: {rows}<br><br>"
            "The file is password protected.<br><br>Best Regards,<br>Risk Management System</body></html>")


def run_search(clients, d1, d2, to_addr, by="", ip="", sender=None) -> dict:
    """Builds the sheet, protects it, e-mails it, deletes it. Returns only {ok, rows, msg} - no data."""
    from core import mcx_cash_report as R
    t0 = _iso()
    entry = {"at": t0, "by": by, "ip": ip, "to": to_addr, "clients": len(clients), "codes": clients,
             "from": dstr(d1), "to_date": dstr(d2), "rows": 0, "status": "failed", "msg": ""}
    tmp = None
    try:
        df, nfiles = collect(clients, d1, d2)
        entry["rows"] = int(len(df))
        if df.empty:
            entry.update(status="no data", msg=f"no rows found ({nfiles} stored file(s) looked at)")
            log(f"search by {by}: {len(clients)} client(s), {dstr(d1)}..{dstr(d2)}: no rows")
            return {"ok": False, "rows": 0, "msg": "Nothing found for those clients in that period - no mail sent."}
        pw = os.getenv("PLD_FILE_PASSWORD", "")
        if not pw:
            raise RuntimeError("the Excel password is not set (Credentials)")
        tmp = root() / "_tmp" / f"PL_DERIVATIVE_{d1:%d%m%Y}_{d2:%d%m%Y}_{dt.datetime.now():%H%M%S}.xlsx"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        with __import__("pandas").ExcelWriter(tmp, engine="openpyxl") as xw:
            df.to_excel(xw, index=False, sheet_name="PL DERIVATIVE")
            ws = xw.sheets["PL DERIVATIVE"]
            for i, c in enumerate(df.columns):
                w = max(len(str(c)), int(df[c].astype(str).str.len().max())) + 2
                ws.column_dimensions[ws.cell(row=1, column=i + 1).column_letter].width = min(w, 40)
        R.protect(str(tmp), pw, log=log)                          # raises if it cannot be protected -> nothing is sent
        (sender or R.send_mail)([to_addr], [], f"PROFIT LOSS DERIVATIVE {dstr(d1)} to {dstr(d2)}",
                                mail_body(len(clients), d1, d2, len(df)), str(tmp), log=log)
        entry.update(status="sent", msg=f"{len(df)} row(s) sent")
        log(f"search by {by}: {len(clients)} client(s), {dstr(d1)}..{dstr(d2)}: {len(df)} row(s) mailed to {to_addr}")
        return {"ok": True, "rows": int(len(df)), "msg": f"Sent to {to_addr} ({len(df)} rows, password protected)."}
    except Exception as e:                                       # noqa: BLE001
        entry["msg"] = f"{type(e).__name__}: {str(e)[:200]}"
        log(f"search by {by} FAILED: {entry['msg']}")
        return {"ok": False, "rows": entry["rows"], "msg": entry["msg"]}
    finally:
        if tmp:
            try:
                Path(tmp).unlink()
            except OSError:
                pass
        _audit(entry)


def request_search(clients_raw, from_date, to_date, to_addr="", by="", ip="", my_email="", background=True) -> dict:
    """Validates, then answers by e-mail in the background. The reply to the caller is only 'started' / an error."""
    clients = parse_clients(clients_raw)
    if not clients:
        raise ValueError("enter at least one client code")
    if len(clients) > MAX_CLIENTS:
        raise ValueError(f"at most {MAX_CLIENTS} client codes at a time")
    d1, d2 = parse_date(from_date), parse_date(to_date or from_date)
    if d2 < d1:
        d1, d2 = d2, d1
    if (d2 - d1).days > MAX_DAYS:
        raise ValueError(f"the period can be at most {MAX_DAYS} days")
    if not password_set():
        raise ValueError("the Excel password is not set - open Credentials and set it first")
    to = check_address((to_addr or my_email or "").strip())
    if not _SEARCH_LOCK.acquire(blocking=False):
        raise Busy("another search is being prepared - try again in a minute")

    def go():
        try:
            run_search(clients, d1, d2, to, by=by, ip=ip)
        finally:
            _SEARCH_LOCK.release()
    if background:
        threading.Thread(target=go, name="pld-search", daemon=True).start()
        return {"ok": True, "started": True, "to": to, "clients": len(clients), "from": dstr(d1), "to_date": dstr(d2)}
    go()
    return {"ok": True}


# ───────────────────────────── status (no data) ─────────────────────────────
def status() -> dict:
    days = list_days()
    st = read_state()
    se = get_settings()
    today = _today()
    return {"name": NAME, "date": dstr(today), "today_present": have_day(today), "fetch": st["fetch"], "fetching": is_fetching(),
            "auto": bool(se["auto"]), "fetch_at": se["fetch_at"], "alert_numbers": se.get("alert_numbers", ""),
            "password_set": password_set(), "days": len(days), "latest": days[0]["date"] if days else "",
            "files": days[:60], "recent": recent_requests(), "allowed_domains": allowed_domains(),
            "searching": _SEARCH_LOCK.locked(), "folder": str(root()), "log": _LOG[-40:]}
