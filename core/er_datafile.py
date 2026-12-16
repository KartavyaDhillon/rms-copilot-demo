"""ENTERPRISE RISK > DATA FILE - the daily DATA_FILE_<ddmmyyyy>.csv (one row per listed company) kept on the console server.

Stand-alone: nothing in the Enterprise Risk report reads or changes it. The card only has a "Data file" window to
import the file (one a day, or many / a whole folder when days were missed) and to export any day or a date range.

Layout under <console data>\\ENTERPRISE RISK\\DATA FILE\\
    originals\\<MON_YYYY>\\DATA_FILE_<ddmmyyyy>.csv     exactly what was imported (a download gives these bytes back)
    versions\\<MON_YYYY>\\DATA_FILE_<ddmmyyyy>_<stamp>.csv   a day that was replaced by a different file / deleted
    tmp\\                                              exports being built (cleaned after an hour)
    index.json  df.log

One file per trade date. The date is the one in the file name (DATA_FILE_15122026.csv = 15-12-2026).
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

FOLDER = "DATA FILE"
EXPECTED = ["Sr.No.", "Company Name", "NSE Symbol", "ISIN No", "BSE Group", "BSE Code", "Latest Market Cap",
            "BSE_Avg Volume('000)_BSE", "BSE_Avg Value_BSE", "NSE_Avg Volume ('000)_NSE", "NSE_Avg Value_NSE", "BSE_Date",
            "BSE_Close", "NSE_Date", "NSE_Close", "Grand Total", "Grand Total_Demat", "SC_Price to BV", "CONS_SC_1"]
NAME_RX = re.compile(r"DATA[_\- ]?FILE[_\- ]*(?:(\d{2})[-_.]?(\d{2})[-_.]?(\d{4})|(\d{4})[-_.](\d{2})[-_.](\d{2}))(?!\d)", re.I)
_LOCK = threading.RLock()


# ───────────────────────────── folders ─────────────────────────────
def data_dir() -> Path:
    v = os.getenv("ER_DATAFILE_DIR", "").strip()
    if v:
        p = Path(v)
    else:
        v = os.getenv("ENTRISK_DIR", "").strip()
        if v:
            p = Path(v) / FOLDER
        else:
            try:
                from core.scheduler import paths
                base = Path(paths.data_root())
            except Exception:                                    # noqa: BLE001
                base = Path(__file__).resolve().parent.parent / "data"
            p = base / "ENTERPRISE RISK" / FOLDER
    p.mkdir(parents=True, exist_ok=True)
    return p


def _sub(name: str) -> Path:
    p = data_dir() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def month_dir(d: dt.date) -> str:
    return f"{d:%b}_{d:%Y}".upper()


def stored_name(d: dt.date) -> str:
    return f"DATA_FILE_{d:%d%m%Y}.csv"


def log(msg: str):
    try:
        with open(data_dir() / "df.log", "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except OSError:
        pass


def _norm(s: str) -> str:
    return " ".join(str(s).replace("﻿", "").split())


# ───────────────────────────── index ─────────────────────────────
def _index_file() -> Path:
    return data_dir() / "index.json"


def _load() -> Dict[str, dict]:
    try:
        d = json.loads(_index_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:                                            # noqa: BLE001
        return {}


def _save(idx: Dict[str, dict]):
    f = _index_file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def parse_date(s) -> Optional[dt.date]:
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError("date must look like 2026-12-15")


def date_in_name(name: str) -> Optional[dt.date]:
    m = NAME_RX.search(os.path.basename(name or ""))
    if not m:
        return None
    try:
        if m.group(1):
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))        # ddmmyyyy / dd-mm-yyyy
        return dt.date(int(m.group(4)), int(m.group(5)), int(m.group(6)))            # yyyy-mm-dd
    except ValueError:
        return None


# ───────────────────────────── checking / importing ─────────────────────────────
def check_name(name: str, date_hint: str = "") -> dt.date:
    """The trade date of a file to import (from its name, else `date_hint`). ValueError says what is wrong."""
    d = date_in_name(name) or parse_date(date_hint)
    if not d:
        raise ValueError(f"{os.path.basename(name or 'file')}: no date in the name (expected DATA_FILE_ddmmyyyy.csv, for example DATA_FILE_15122026.csv)")
    if d > dt.date.today() or d < dt.date(2000, 1, 1):
        raise ValueError(f"{os.path.basename(name)}: the date {d:%d-%m-%Y} is not a valid trade date")
    return d


def inspect(path: Path) -> dict:
    """{rows, sha1, bytes} of a data file; ValueError if it is not a DATA FILE (wrong header, empty, ragged rows)."""
    size = path.stat().st_size
    if size < 50:
        raise ValueError("the file is empty")
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    rows = bad = 0
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rd = csv.reader(f)
        try:
            head = next(rd)
        except StopIteration:
            raise ValueError("the file is empty")
        got = [_norm(c) for c in head]
        want = [_norm(c) for c in EXPECTED]
        if got != want:
            miss = [c for c in want if c not in got]
            extra = [c for c in got if c not in want]
            why = "the columns are not those of a DATA FILE"
            if miss:
                why += " - missing: " + ", ".join(miss[:4]) + ("…" if len(miss) > 4 else "")
            if extra:
                why += " - unexpected: " + ", ".join(extra[:4]) + ("…" if len(extra) > 4 else "")
            if not miss and not extra:
                why += " - same columns in a different order"
            raise ValueError(why)
        for r in rd:
            if not any(r):
                continue
            rows += 1
            if len(r) != len(want):
                bad += 1
    if rows < 100:
        raise ValueError(f"only {rows} row(s) - not a complete DATA FILE")
    if bad > max(5, rows // 50):
        raise ValueError(f"{bad} rows have the wrong number of columns - the file looks damaged")
    return {"rows": rows, "sha1": h.hexdigest(), "bytes": size}


def finish_import(tmp: Path, name: str, d: dt.date, by: str = "", replace: bool = False) -> dict:
    """Store an uploaded temp file for date d. status: added | same | replaced | exists (a different file is already stored)."""
    base = os.path.basename(name)
    try:
        info = inspect(tmp)
    except ValueError as e:
        tmp.unlink(missing_ok=True)
        log(f"REFUSED {base}: {e}")
        return {"ok": False, "name": base, "status": "refused", "error": str(e)}
    key = d.isoformat()
    with _LOCK:
        idx = _load()
        old = idx.get(key)
        dest = _sub("originals") / month_dir(d) / stored_name(d)
        if old and old.get("sha1") == info["sha1"] and dest.is_file():
            tmp.unlink(missing_ok=True)
            return {"ok": True, "name": base, "date": key, "status": "same", "rows": info["rows"]}
        if old and dest.is_file() and not replace:
            tmp.unlink(missing_ok=True)
            return {"ok": False, "name": base, "date": key, "status": "exists", "rows": info["rows"], "old_rows": old.get("rows"),
                    "error": f"{d:%d-%m-%Y} is already stored with a different file ({old.get('rows')} rows, new one {info['rows']}) - tick "
                             f"'Replace a stored day that differs' to overwrite it"}
        status = "added"
        if old and dest.is_file():
            vdir = _sub("versions") / month_dir(d)
            vdir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dest), str(vdir / f"DATA_FILE_{d:%d%m%Y}_{dt.datetime.now():%Y%m%d%H%M%S}.csv"))
            status = "replaced"
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        shutil.move(str(tmp), str(part))
        os.replace(part, dest)
        idx[key] = {"date": key, "name": dest.name, "rows": info["rows"], "bytes": info["bytes"], "sha1": info["sha1"],
                    "imported_at": dt.datetime.now().isoformat(timespec="seconds"), "by": by or "", "src_name": base}
        _save(idx)
    log(f"{status.upper()} {d:%d-%m-%Y} {base} rows={info['rows']} by={by}")
    return {"ok": True, "name": base, "date": key, "status": status, "rows": info["rows"]}


def delete_day(d: dt.date, by: str = "") -> dict:
    """Removes a day from the list; the file is moved to versions\\ (not destroyed)."""
    with _LOCK:
        idx = _load()
        key = d.isoformat()
        old = idx.pop(key, None)
        if not old:
            raise KeyError(f"{d:%d-%m-%Y} is not stored")
        src = _sub("originals") / month_dir(d) / stored_name(d)
        if src.is_file():
            vdir = _sub("versions") / month_dir(d)
            vdir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(vdir / f"DATA_FILE_{d:%d%m%Y}_deleted_{dt.datetime.now():%Y%m%d%H%M%S}.csv"))
        _save(idx)
    log(f"DELETED {d:%d-%m-%Y} by={by}")
    return {"ok": True, "date": key}


# ───────────────────────────── listing ─────────────────────────────
def entries(d1: Optional[dt.date] = None, d2: Optional[dt.date] = None) -> List[dict]:
    out = []
    for key, e in _load().items():
        try:
            d = dt.date.fromisoformat(key)
        except ValueError:
            continue
        if (d1 and d < d1) or (d2 and d > d2):
            continue
        out.append(dict(e, date=key, day=f"{d:%a}", date_text=f"{d:%d-%m-%Y}", month=month_dir(d)))
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def _missing_recent(idx: Dict[str, dict], days: int = 30) -> List[str]:
    """Trading days of the last `days` calendar days (today excluded) with no stored file."""
    try:
        from core.scheduler import helpers as H
        is_td = H.is_trading_day
    except Exception:                                            # noqa: BLE001
        is_td = lambda d: d.weekday() < 5                        # noqa: E731
    out = []
    today = dt.date.today()
    first = min(idx) if idx else None
    for n in range(1, days + 1):
        d = today - dt.timedelta(days=n)
        if first and d.isoformat() < first:
            break
        try:
            ok = is_td(d)
        except Exception:                                        # noqa: BLE001
            ok = d.weekday() < 5
        if ok and d.isoformat() not in idx:
            out.append(f"{d:%d-%m-%Y}")
    return out


def status() -> dict:
    idx = _load()
    keys = sorted(idx)
    latest = idx[keys[-1]] if keys else None
    today = dt.date.today().isoformat()
    months: Dict[str, int] = {}
    for k in keys:
        months[month_dir(dt.date.fromisoformat(k))] = months.get(month_dir(dt.date.fromisoformat(k)), 0) + 1
    return {"ok": True, "count": len(keys), "first": keys[0] if keys else "", "latest": keys[-1] if keys else "",
            "latest_rows": latest.get("rows") if latest else 0, "latest_at": latest.get("imported_at") if latest else "",
            "latest_by": latest.get("by") if latest else "", "today_in": today in idx,
            "missing": _missing_recent(idx), "months": [{"month": m, "n": n} for m, n in months.items()],
            "folder": str(data_dir())}


# ───────────────────────────── export ─────────────────────────────
def file_path(d: dt.date) -> Path:
    p = _sub("originals") / month_dir(d) / stored_name(d)
    if not p.is_file() or str(d.isoformat()) not in _load():
        raise FileNotFoundError(f"{d:%d-%m-%Y} is not stored")
    return p


def _clean_tmp(older_s: int = 3600):
    t = _sub("tmp")
    now = time.time()
    for p in t.iterdir():
        try:
            if p.is_file() and now - p.stat().st_mtime > older_s:
                p.unlink()
        except OSError:
            pass


def make_xlsx(d: dt.date) -> Path:
    src = file_path(d)
    _clean_tmp()
    import pandas as pd
    out = _sub("tmp") / f"DATA_FILE_{d:%d%m%Y}.xlsx"
    df = pd.read_csv(src, dtype=str, keep_default_na=False, encoding="utf-8-sig", encoding_errors="replace")
    with pd.ExcelWriter(out, engine="xlsxwriter") as w:
        df.to_excel(w, index=False, sheet_name="DATA FILE")
        ws = w.sheets["DATA FILE"]
        ws.freeze_panes(1, 0)
        for i, c in enumerate(df.columns):
            ws.set_column(i, i, min(40, max(len(str(c)), int(df[c].astype(str).str.len().head(500).max() or 0)) + 2))
    return out


MAX_ZIP_DAYS = 400


def make_zip(d1: dt.date, d2: dt.date, fmt: str = "csv") -> Path:
    if fmt not in ("csv", "xlsx"):
        raise ValueError("format must be csv or xlsx")
    if d2 < d1:
        d1, d2 = d2, d1
    ds = [e["date"] for e in entries(d1, d2)]
    if not ds:
        raise FileNotFoundError("no data file is stored between those dates")
    if len(ds) > MAX_ZIP_DAYS:
        raise ValueError(f"too many days ({len(ds)}) - choose at most {MAX_ZIP_DAYS}")
    _clean_tmp()
    stamp = f"{dt.datetime.now():%H%M%S}"
    z = _sub("tmp") / f"DATA_FILE_{d1:%d%m%Y}_to_{d2:%d%m%Y}_{fmt}_{stamp}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(ds):
            d = dt.date.fromisoformat(k)
            if fmt == "csv":
                zf.write(file_path(d), f"{month_dir(d)}/{stored_name(d)}")
            else:
                x = make_xlsx(d)
                zf.write(x, f"{month_dir(d)}/{x.name}")
                x.unlink(missing_ok=True)
    return z
