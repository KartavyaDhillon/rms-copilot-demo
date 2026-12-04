"""EXIT CONTACT CLEAN-UP  -  when an employee leaves (Darwinbox exit clearance), remove his e-mail id and mobile number
from the console and from the master Excel lists, by itself, and keep a file saying what was found and removed.

Called at the end of every Darwinbox exit-clearance run (darwin_lib.run_once).  It never stops that run: every problem
here is caught, written to the run log, and tried again on the next run.

For every leaver (e-mail and mobile separately) it
  1. searches the console's own places (settings, card alert lists, saved schedules - the same search as the top-bar
     "Change email / number" tool) and REMOVES the value there;
  2. searches the master Excel files used by PROBABLE and PHYSICAL DELIVERY (every sheet, every cell; lists such as
     'a@x.com, b@x.com' keep the other addresses) and REMOVES the value there - a dated backup of the workbook is saved
     first, in a '_exit_cleanup_backup' folder next to it;
  3. writes one line per place to  Exit_Contact_Cleanup.xlsx  (in this process's outputs folder):  where it was
     found and removed, or  'NOT FOUND anywhere'.
Rules
  * a leaver who is the ONLY address in a list (a TO cell, a setting) leaves that list empty: the value is removed, the
    row stays, and the line is marked 'LIST NOW EMPTY - assign a new recipient' (also written to the run log);
  * login / sender / mailbox settings are never touched (the console would stop sending) - they are reported as
    'FOUND - NOT removed' so a person can look;
  * an Excel file that is open (locked) is retried on the next run; nothing is marked done until it was saved;
  * a person is looked at again only for a NEW value (e.g. HR later supplies the mobile number).
Switches (.env):  EXIT_CLEANUP=off  stops it;  EXIT_CLEANUP_DRY=1  only reports what it would remove;
                  EXIT_CLEANUP_DAYS=30  how far back the e-mailed leavers are considered;
                  EXIT_CLEANUP_MASTER_FILES=path;path  extra master files / folders to clean (besides PROBABLE\\MASTER and
                  the Physical Delivery master folder)."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
from pathlib import Path
from typing import Callable, Dict, List, Optional

LOG_NAME = "Exit_Contact_Cleanup.xlsx"
STATE_NAME = "exit_contact_cleanup.json"
BACKUP_DIR = "_exit_cleanup_backup"
USER = "darwinbox-auto"
# settings that identify a login / sender / mailbox: removing them would stop the console sending mail
_PROTECT_KEY = re.compile(r"(^|[_.\[])(USER|USERNAME|LOGIN|SMTP\w*|POP3?\w*|IMAP\w*|SENDER|MAILBOX|ACCOUNT|IDENTITY|FROM\w*)([_.\]]|$)"
                          r"|REPLY_?TO", re.I)
_HEADERS = ["Date / time", "Employee", "Emp ID", "Contact", "Value", "Where", "Result", "Note"]
_RECIPIENT_HEAD = re.compile(r"^\s*(to|cc|bcc|recipients?|email\s*to|email\s*cc)\s*$", re.I)


def _on(name: str, default: str = "on") -> bool:
    return os.getenv(name, default).strip().lower() not in ("0", "off", "false", "no")


# ───────────────────────────── helpers ─────────────────────────────
def _digits10(val) -> Optional[str]:
    from core import contact_replace as CR
    return CR._digits10(val if isinstance(val, str) else str(val))


def _valid(kind: str, value: str) -> Optional[str]:
    """Normalised value, or None when it is not a usable e-mail / 10-digit phone."""
    from core import contact_replace as CR
    try:
        return CR.clean_value(kind, value, "x")
    except ValueError:
        return None


def master_files() -> List[Path]:
    """The master Excel workbooks to clean (existing files only, no temp '~$' files, no duplicates)."""
    folders: List[Path] = []
    folders.append(Path(os.getenv("PROBABLE_FOLDER", r"D:\PROBABLE")) / "MASTER")
    try:
        from core.pipelines import physdel_cfg
        folders.append(Path(physdel_cfg.main_dir()))
    except Exception:                                                      # noqa: BLE001
        pass
    for extra in re.split(r"[;\n]+", os.getenv("EXIT_CLEANUP_MASTER_FILES", "")):
        if extra.strip():
            folders.append(Path(extra.strip()))
    out, seen = [], set()
    for f in folders:
        cands = [f] if f.is_file() else (sorted(f.glob("*.xlsx")) if f.is_dir() else [])
        for p in cands:
            if p.suffix.lower() == ".xlsx" and not p.name.startswith("~$") and str(p).lower() not in seen:
                seen.add(str(p).lower())
                out.append(p)
    return out


def _cell_str(v) -> Optional[str]:
    if isinstance(v, str):
        return v
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return None


# ───────────────────────────── master Excel files ─────────────────────────────
def clean_workbook(path: Path, targets: List[dict], dry: bool, now: dt.datetime) -> dict:
    """Remove every target value from one workbook.  targets: [{'kind','value'}].  Returns
    {'hits': [{target, sheet, cell, column, before, after, emptied}], 'saved': bool, 'error': str}."""
    import openpyxl
    from core import contact_replace as CR
    res = {"hits": [], "saved": False, "error": ""}
    try:
        wb = openpyxl.load_workbook(path)
    except Exception as e:                                                 # noqa: BLE001
        res["error"] = f"could not open: {type(e).__name__}: {e}"
        return res
    changed = False
    for ws in wb.worksheets:
        heads = {}
        for c in ws[1] if ws.max_row else []:
            if c.value not in (None, ""):
                heads[c.column] = str(c.value).strip()
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                s = _cell_str(v)
                if s is None or not s.strip() or s.lstrip().startswith("="):
                    continue
                for t in targets:
                    kind, val = t["kind"], t["value"]
                    if isinstance(v, str):
                        new, n = CR.transform(s, kind, val, "")
                        if not n:
                            continue
                        new = new.strip(" ,;\n")                             # no stray separator / space left behind
                    else:                                                  # a number cell: a phone number typed as a number
                        if kind != "phone" or len(s) < 10 or s[-10:] != _digits10(val):
                            continue
                        new, n = "", 1
                    emptied = not new.strip()
                    res["hits"].append({"target": t, "sheet": ws.title, "cell": c.coordinate,
                                        "column": heads.get(c.column, ""), "before": s[:200],
                                        "after": ("" if emptied else new[:200]), "emptied": emptied,
                                        "alert": emptied and bool(_RECIPIENT_HEAD.match(heads.get(c.column, "")))})
                    if not dry:
                        c.value = None if emptied else new
                        changed = True
                    v, s = c.value, (_cell_str(c.value) or "")
                    if not s.strip():
                        break
    if changed and not dry:
        try:
            bdir = path.parent / BACKUP_DIR
            bdir.mkdir(exist_ok=True)
            shutil.copy2(path, bdir / f"{path.stem}_{now:%Y%m%d_%H%M%S}{path.suffix}")
            tmp = path.with_name(f"~tmp_{path.name}")
            wb.save(tmp)
            os.replace(tmp, path)
            res["saved"] = True
        except Exception as e:                                             # noqa: BLE001  (file open in Excel, no rights ...)
            res["error"] = f"could not save: {type(e).__name__}: {e}"
            res["hits"] = [dict(h, pending=True) for h in res["hits"]]
    return res


# ───────────────────────────── console places ─────────────────────────────
def clean_console(kind: str, value: str, dry: bool, log) -> dict:
    """Remove the value from the console's settings / schedules.  Returns {'rows': [...], 'error': ''}."""
    from core import contact_replace as CR
    rows, err = [], ""
    try:
        items = CR.scan(kind, value)
    except Exception as e:                                                 # noqa: BLE001
        return {"rows": [], "error": f"{type(e).__name__}: {e}"}
    ok_ids, by_id = [], {}
    for it in items:
        by_id[it["id"]] = it
        key = it.get("key") or ""
        if _PROTECT_KEY.search(key):
            rows.append({"where": f"{it['where']} > {it['field']}", "result": "FOUND - NOT removed",
                         "note": "login / sender setting - change it by hand"})
            continue
        prev = it.get("preview") or ""
        empty_after = len(prev) < 160 and not CR.transform(prev, kind, value, "")[0].strip()
        it["_empty"] = empty_after
        ok_ids.append(it["id"])
    if ok_ids and not dry:
        try:
            r = CR.replace(kind, value, "", "", ok_ids, USER)
            bad = {s["id"]: s["why"] for s in (r.get("skipped") or [])}
        except Exception as e:                                             # noqa: BLE001
            bad, err = {i: f"{type(e).__name__}: {e}" for i in ok_ids}, f"{type(e).__name__}: {e}"
        for i in ok_ids:
            it = by_id[i]
            where = f"{it['where']} > {it['field']}"
            if i in bad:
                rows.append({"where": where, "result": "FOUND - not removed", "note": bad[i]})
            else:
                rows.append({"where": where, "result": "Removed",
                             "note": "LIST NOW EMPTY - assign a new recipient" if it.get("_empty") else "",
                             "empty": bool(it.get("_empty"))})
    else:
        for i in ok_ids:
            it = by_id[i]
            rows.append({"where": f"{it['where']} > {it['field']}", "result": "FOUND (dry run - not removed)",
                         "note": "", "empty": bool(it.get("_empty"))})
    return {"rows": rows, "error": err}


# ───────────────────────────── memory + report file ─────────────────────────────
def _load(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:                                                      # noqa: BLE001
        return {}


def _save(path: Path, doc: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def write_report(path: Path, rows: List[list]) -> None:
    """Append rows to the cleanup workbook (created with a header + colours on first use)."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    if path.exists():
        wb = openpyxl.load_workbook(path)
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Cleanup log"
        ws.append(_HEADERS)
        for c in ws[1]:
            c.font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
            c.fill = PatternFill("solid", fgColor="1F3864")
            c.alignment = Alignment(horizontal="center", vertical="center")
        for col, w in zip("ABCDEFGH", (19, 28, 12, 9, 34, 62, 30, 44)):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"
    thin = Side(style="thin", color="BFBFBF")
    fills = {"Removed": "E2EFDA", "NOT FOUND": "EDEDED", "FOUND": "FFF2CC", "PENDING": "FCE4D6"}
    for r in rows:
        ws.append(r)
        res = str(r[6])
        fill = next((v for k, v in fills.items() if res.startswith(k)), None)
        if "LIST NOW EMPTY" in str(r[7]):
            fill = "F8CBAD"
        for c in ws[ws.max_row]:
            c.font = Font(name="Arial", size=9)
            c.alignment = Alignment(vertical="top", wrap_text=True)
            c.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            if fill:
                c.fill = PatternFill("solid", fgColor=fill)
    ws.auto_filter.ref = f"A1:H{ws.max_row}"
    tmp = path.with_name(f"~tmp_{path.name}")
    wb.save(tmp)
    os.replace(tmp, path)


# ───────────────────────────── the run ─────────────────────────────
def employees_from_state(state: dict, mobiles: Dict[str, str], now: Optional[dt.datetime] = None) -> List[dict]:
    """Leavers e-mailed in the last EXIT_CLEANUP_DAYS days: [{name, emp_id, email, mobile}]."""
    now = now or dt.datetime.now()
    days = int(os.getenv("EXIT_CLEANUP_DAYS", "30") or 30)
    out = []
    for key, v in (state.get("sent") or {}).items():
        try:
            at = dt.datetime.strptime(v.get("sent_at", ""), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            at = now
        if (now - at).days > days:
            continue
        rec = v.get("record") or {}
        emp = str(v.get("emp_code") or key)
        mob = (rec.get("Mobile No.") or "").strip() or mobiles.get(key) or mobiles.get(emp) or ""
        out.append({"name": v.get("name") or rec.get("Name") or "", "emp_id": emp,
                    "email": (rec.get("E-mail id") or "").strip(), "mobile": str(mob).strip()})
    return out


def run(employees: List[dict], out_dir: Path, state_dir: Path, log: Callable[[str], None] = print,
        warn: Callable[[str], None] = print, protect_emails: Optional[List[str]] = None,
        now: Optional[dt.datetime] = None) -> dict:
    """Clean the contacts of `employees`.  Never raises.  Returns {'done': n, 'removed': n, 'empty': [...], 'pending': n}."""
    summary = {"done": 0, "removed": 0, "empty": [], "pending": 0}
    try:
        if not _on("EXIT_CLEANUP"):
            return summary
        dry = _on("EXIT_CLEANUP_DRY", "off")
        now = now or dt.datetime.now()
        out_dir, state_dir = Path(out_dir), Path(state_dir)
        sp = state_dir / STATE_NAME
        mem = _load(sp)
        done = mem.setdefault("done", {})
        carry = mem.setdefault("unwritten_rows", [])
        protect = {e.strip().lower() for e in (protect_emails or []) if e}
        todo = []                                                           # [(employee, kind, normalised value, shown value)]
        for e in employees:
            for kind, raw in (("email", e.get("email")), ("phone", e.get("mobile"))):
                if not (raw or "").strip():
                    continue
                v = _valid(kind, raw)
                k = f"{e['emp_id']}|{kind}|{v or raw.strip().lower()}"
                if k in done:
                    continue
                if v is None:
                    done[k] = now.isoformat(timespec="seconds")             # not a usable value: nothing to search for
                    continue
                if kind == "email" and v.lower() in protect:
                    done[k] = now.isoformat(timespec="seconds")
                    warn(f"Exit clean-up: {e['name']} ({e['emp_id']}) uses the same e-mail as a login / sender setting - not removed, check by hand.")
                    continue
                todo.append((e, kind, v, k))
        if not todo and not carry:
            _save(sp, mem)
            return summary
        stamp = now.strftime("%Y-%m-%d %H:%M")
        rows: List[list] = list(carry)
        results = {t[3]: [] for t in todo}                                  # key -> [(where, result, note, empty)]
        pending_keys = set()
        if todo:
            log(f"Exit clean-up: {len(todo)} contact value(s) of {len({t[0]['emp_id'] for t in todo})} leaver(s) to remove"
                + (" (DRY RUN - nothing is changed)" if dry else ""))
        for e, kind, v, k in todo:                                          # console places
            r = clean_console(kind, v, dry, log)
            for x in r["rows"]:
                results[k].append((x["where"], x["result"], x.get("note", ""), bool(x.get("empty"))))
            if r["error"]:
                pending_keys.add(k)
                results[k].append(("Console settings", "PENDING", f"could not finish: {r['error']}", False))
        targets = [{"kind": kind, "value": v, "_k": k} for _e, kind, v, k in todo]
        for path in (master_files() if targets else []):                    # master Excel files
            r = clean_workbook(path, targets, dry, now)
            if r["error"]:
                warn(f"Exit clean-up: {path.name}: {r['error']} - will be tried again on the next run")
                for t in targets:
                    pending_keys.add(t["_k"])
                    results[t["_k"]].append((str(path), "PENDING", r["error"], False))
                continue
            for h in r["hits"]:
                results[h["target"]["_k"]].append((
                    f"{path.name} > {h['sheet']} > {h['cell']}" + (f" ({h['column']})" if h["column"] else ""),
                    "FOUND (dry run - not removed)" if dry else "Removed",
                    ("LIST NOW EMPTY - assign a new recipient.  " if h["alert"] else "") + f"was: {h['before']}",
                    h["alert"]))
        for e, kind, v, k in todo:
            res = results[k]
            shown = v
            label = "E-mail" if kind == "email" else "Mobile"
            if not res:
                rows.append([stamp, e["name"], e["emp_id"], label, shown, "console + master Excel files", "NOT FOUND anywhere", ""])
                log(f"Exit clean-up: {e['name']} ({e['emp_id']}) {label} {shown}: not found anywhere")
            for where, result, note, empty in res:
                rows.append([stamp, e["name"], e["emp_id"], label, shown, where, result, note])
                if result == "Removed":
                    summary["removed"] += 1
                if empty:
                    summary["empty"].append(f"{e['name']} ({e['emp_id']}) - {where}")
                    warn(f"Exit clean-up ALERT: after removing {e['name']} ({e['emp_id']}) the list at {where} is EMPTY - assign a new recipient.")
            if res:
                log(f"Exit clean-up: {e['name']} ({e['emp_id']}) {label} {shown}: "
                    + ", ".join(sorted({r[1] for r in res})) + f" in {len(res)} place(s)")
            if k not in pending_keys:
                done[k] = now.isoformat(timespec="seconds")
                summary["done"] += 1
            else:
                summary["pending"] += 1
        try:
            write_report(out_dir / LOG_NAME, rows)
            mem["unwritten_rows"] = []
            if rows:
                log(f"Exit clean-up: {len(rows)} line(s) written to {LOG_NAME}")
        except Exception as e2:                                             # noqa: BLE001  (workbook open in Excel)
            mem["unwritten_rows"] = rows[-2000:]
            warn(f"Exit clean-up: {LOG_NAME} could not be written now ({type(e2).__name__}: {e2}) - saved for the next run")
        _save(sp, mem)
    except Exception as e:                                                  # noqa: BLE001  - this must never stop the Darwinbox run
        try:
            warn(f"Exit clean-up skipped this time ({type(e).__name__}: {e}) - the Darwinbox run is not affected")
        except Exception:                                                   # noqa: BLE001
            pass
    return summary
