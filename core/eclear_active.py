"""core/eclear_active.py - ONE switch for the MCX eclear (TCS BANCS) login: which of two IDs every process uses.

WHY
    The same eclear login is stored under four setting groups (see core/cred_links.py):
        SA_MCX_DEPOSIT_*   CTCL_MCX90_*   RECO_MCX_*   SCHED_MCX_ECLEAR_*   (+ the RSA token path, SCHED_MCX_ECLEAR_RSA_*)
    About 15 process files read those names directly. Instead of editing every one, this module keeps TWO slots and COPIES the
    active slot into all four groups. Nothing else in the console changes: they keep reading the names they always read.

SLOTS  (settings, written through core.scheduler.envstore, live - no restart)
    .env        ECLEAR_ACTIVE=1|2          ECLEAR_IDn_USER     ECLEAR_IDn_RSA_SDTID     ECLEAR_IDn_RSA_ZIP
    .env.local  ECLEAR_IDn_PASSWORD        ECLEAR_UNLOCK_HASH

LOCK
    Slot 1 is seeded from the values that work today (first time the popup is opened). From then on the four groups are
    MANAGED: edits to those keys from the process Credentials windows / Scheduler Connections are ignored (strip_managed) -
    change them only here. Opening Change ID, switching and editing ask for the Change-ID password (its own password, set in the
    popup, stored only as a salted hash in .env.local as ECLEAR_UNLOCK_HASH - NOT the Credentials password). The popup sends it with
    each action and the server checks it each time.

RULES
    * Never switches while a process is logged in to TCS BANCS (state busy / clash) - a run keeps the ID it logged in with.
    * Never switches to a slot that has no user, no password or no RSA token file on this PC.
    * Secrets are never returned by the API: only {"set": true} and a short path hint.
    * Every change is written to the Scheduler audit and to .eclear_active.json (who, when, from, to).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parent.parent
LOG_FILE = REPO / ".eclear_active.json"
DEFAULT_ID = "56720CMMKR014139"                       # the console's shared eclear user id today (not a secret)

# every process / screen reads one of these; they all follow the active slot
USER_KEYS = ("SA_MCX_DEPOSIT_USER", "CTCL_MCX90_USER", "RECO_MCX_USER", "SCHED_MCX_ECLEAR_USER_ID")
PASS_KEYS = ("SA_MCX_DEPOSIT_PASSWORD", "CTCL_MCX90_PASSWORD", "RECO_MCX_PASSWORD", "SCHED_MCX_ECLEAR_PASSWORD")
RSA_SDTID_KEY = "SCHED_MCX_ECLEAR_RSA_SDTID"
RSA_ZIP_KEY = "SCHED_MCX_ECLEAR_RSA_ZIP"
MANAGED_KEYS = frozenset(USER_KEYS + PASS_KEYS + (RSA_SDTID_KEY, RSA_ZIP_KEY))

USED_BY = ["Client Prudential Limit", "R1-R2 Comparison", "PROBABLE", "LIVE ALLOCATION", "MCX CASH MAINTENANCE", "MCX COMM LIMIT",
           "OBLIGATION REPORT", "Short Allocation (MCX Deposit)", "CTCL vs NMASS (MCX 90%)", "Margin Shortage 15-min", "RECONCILIATION",
           "MCX HOURLY SURVEILLANCE (Scheduler)"]

SLOTS = (1, 2)
_lock = threading.Lock()
_fails: List[float] = []                              # times of wrong passwords (rate limit)
MAX_FAILS, FAIL_WINDOW, LOCK_SECONDS = 5, 300, 60


# ───────────────────────── env helpers ─────────────────────────
def _k(slot: int, field: str) -> str:
    return f"ECLEAR_ID{int(slot)}_{field}"


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _envstore():
    from core.scheduler import envstore
    return envstore


def _put(shared: Dict[str, str], local: Dict[str, str]) -> None:
    """Write our own keys (non-secret -> .env, secret -> .env.local). Also live in os.environ (envstore.write does that)."""
    es = _envstore()
    if shared:
        es.write(es.shared_file(), "eclear id switch", shared)
    if local:
        es.write(es.local_file(), "eclear id switch", local)


def _put_groups(updates: Dict[str, str]) -> None:
    """Write the managed keys into EVERY .env file that already defines them (a stale copy would win after a reload)."""
    from core import cred_links
    cred_links._write(updates)


def _first(*names: str) -> str:
    for n in names:
        v = _env(n)
        if v:
            return v
    return ""


# ───────────────────────── slots ─────────────────────────
def managed() -> bool:
    """True once slot 1 exists - from then on the four groups follow the switch and are locked elsewhere."""
    return bool(_env(_k(1, "USER"))) and _env("ECLEAR_ACTIVE") in ("1", "2")


def active() -> int:
    return int(_env("ECLEAR_ACTIVE") or 1) if _env("ECLEAR_ACTIVE") in ("1", "2") else 1


def _slot(slot: int) -> dict:
    return {"user": _env(_k(slot, "USER")), "password": _env(_k(slot, "PASSWORD")),
            "sdtid": _env(_k(slot, "RSA_SDTID")), "zip": _env(_k(slot, "RSA_ZIP"))}


def _seed_values() -> dict:
    """What works today = slot 1."""
    return {"user": _first(*USER_KEYS) or DEFAULT_ID, "password": _first(*PASS_KEYS),
            "sdtid": _env(RSA_SDTID_KEY), "zip": _env(RSA_ZIP_KEY)}


def ensure_seeded() -> bool:
    """First time: copy the values that work today into slot 1 and mark slot 1 active. Changes no running behaviour."""
    with _lock:
        if managed():
            return False
        s = _seed_values()
        shared = {_k(1, "USER"): s["user"], _k(1, "RSA_SDTID"): s["sdtid"], _k(1, "RSA_ZIP"): s["zip"], "ECLEAR_ACTIVE": "1"}
        local = {_k(1, "PASSWORD"): s["password"]} if s["password"] else {}
        _put(shared, local)
        _log_event("seed", "", 0, 1)
        return True


def _hint(path: str) -> str:
    if not path:
        return ""
    p = Path(path)
    parts = [x for x in (p.parent.name, p.name) if x]
    return "...\\" + "\\".join(parts)


def _token_found(s: dict) -> bool:
    for key in ("sdtid", "zip"):
        if s.get(key) and os.path.isfile(s[key]):
            return True
    return False


def slot_ready(slot: int) -> Tuple[bool, str]:
    s = _slot(slot)
    if not s["user"]:
        return False, f"ID {slot} has no user ID."
    if not s["password"]:
        return False, f"ID {slot} has no password."
    if not (s["sdtid"] or s["zip"]):
        return False, f"ID {slot} has no RSA token path."
    if not _token_found(s):
        return False, f"ID {slot}: the RSA token file was not found on this PC (check the path in Token paths)."
    return True, ""


def _tcs_state() -> str:
    try:
        from core import tcs_status
        return str((tcs_status.status() or {}).get("state") or "unknown")
    except Exception:
        return "unknown"


def _last() -> dict:
    try:
        raw = json.loads(LOG_FILE.read_text(encoding="utf-8"))
        return raw.get("last") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def describe() -> dict:
    """For the popup. No secrets: a password is only {"set": true}, a token path only a short hint."""
    try:
        ensure_seeded()
    except Exception:
        pass
    act = active()
    slots = {}
    for n in SLOTS:
        s = _slot(n)
        ok, why = slot_ready(n)
        slots[str(n)] = {"slot": n, "user": s["user"], "password_set": bool(s["password"]),
                         "sdtid_hint": _hint(s["sdtid"]), "zip_hint": _hint(s["zip"]),
                         "token_found": _token_found(s), "token_set": bool(s["sdtid"] or s["zip"]),
                         "ready": ok, "why_not": why, "active": n == act}
    return {"managed": managed(), "active": act, "slots": slots, "used_by": USED_BY, "last": _last(),
            "unlock_set": bool(_env("ECLEAR_UNLOCK_HASH")), "tcs_state": _tcs_state()}


# ───────────────────────── console password ─────────────────────────
def _hash(code: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(8)
    dk = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), salt.encode("ascii"), 120_000).hex()
    return f"{salt}${dk}"


def _password_ok(pw: str) -> bool:
    """The Change-ID password (set in the Change ID popup; only a salted hash is stored). Not the Credentials password."""
    stored = _env("ECLEAR_UNLOCK_HASH")
    if not stored or "$" not in stored:
        return False
    salt, _, _dk = stored.partition("$")
    return hmac.compare_digest(_hash(pw or "", salt), stored)


def check_code(code: str) -> None:
    """Raises ValueError (plain message) when the password is wrong / not set yet, or the entry is rate limited."""
    now = time.time()
    _fails[:] = [t for t in _fails if now - t < FAIL_WINDOW]
    if len(_fails) >= MAX_FAILS and now - _fails[-1] < LOCK_SECONDS:
        raise ValueError(f"Too many wrong passwords. Try again in {int(LOCK_SECONDS - (now - _fails[-1])) + 1} seconds.")
    if not _env("ECLEAR_UNLOCK_HASH"):
        raise ValueError("No Change-ID password is set yet. Create one first.")
    if not (code or "") or not _password_ok(code):
        _fails.append(now)
        raise ValueError("Wrong password.")
    _fails.clear()


def verify(code: str) -> dict:
    check_code(code)
    return {}


def set_unlock_code(new_code: str, current_code: str = "", who: str = "") -> dict:
    """First time: just sets it. After that the current password is needed to change it."""
    new_code = (new_code or "").strip()
    if len(new_code) < 4:
        raise ValueError("The password must be at least 4 characters.")
    if _env("ECLEAR_UNLOCK_HASH"):
        check_code(current_code)
    _put({}, {"ECLEAR_UNLOCK_HASH": _hash(new_code)})
    _audit(who, "eclear.unlock_code", {"changed": True})
    return describe()


# ───────────────────────── apply ─────────────────────────
def _apply(slot: int) -> None:
    """Copy slot -> the four groups + the RSA path of the Scheduler connection. Always writes BOTH token fields."""
    s = _slot(slot)
    up: Dict[str, str] = {}
    for k in USER_KEYS:
        up[k] = s["user"]
    for k in PASS_KEYS:
        up[k] = s["password"]
    up[RSA_SDTID_KEY] = s["sdtid"]
    up[RSA_ZIP_KEY] = s["zip"]
    _put_groups(up)
    _put({"ECLEAR_ACTIVE": str(slot)}, {})


def _guard_free() -> None:
    st = _tcs_state()
    if st in ("busy", "clash"):
        raise ValueError("A process is logged in to TCS BANCS right now. Wait until it is Free, then switch.")


def switch(slot: int, code: str, who: str = "") -> dict:
    if slot not in SLOTS:
        raise ValueError("Choose ID 1 or ID 2.")
    ensure_seeded()
    check_code(code)
    ok, why = slot_ready(slot)
    if not ok:
        raise ValueError(why)
    _guard_free()
    with _lock:
        prev = active()
        _apply(slot)
        _log_event("switch", who, prev, slot)
    _audit(who, "eclear.switch", {"from": prev, "to": slot})
    _drop_status_cache()
    return describe()


def save_slot(slot: int, code: str, user: str = "", password: str = "", who: str = "") -> dict:
    """Edit ID n's user / password. Blank = keep. If it is the active slot the groups are updated too."""
    if slot not in SLOTS:
        raise ValueError("Choose ID 1 or ID 2.")
    ensure_seeded()
    check_code(code)
    user, password = (user or "").strip(), (password or "").strip()
    if "\n" in user + password or "\r" in user + password:
        raise ValueError("Values must be a single line.")
    changed = []
    shared, local = {}, {}
    if user and user != _env(_k(slot, "USER")):
        shared[_k(slot, "USER")] = user
        changed.append("user")
    if password:
        local[_k(slot, "PASSWORD")] = password
        changed.append("password")
    if not changed:
        return describe()
    if slot == active():
        _guard_free()
    with _lock:
        _put(shared, local)
        if slot == active():
            _apply(slot)
    _audit(who, "eclear.slot_edit", {"slot": slot, "changed_fields": changed})
    _drop_status_cache()
    return describe()


def save_tokens(code: str, paths: Dict[str, Dict[str, str]], who: str = "") -> dict:
    """paths = {"1": {"sdtid": "...", "zip": "..."}, "2": {...}}. A key that is left out / None keeps the old value; "" clears."""
    ensure_seeded()
    check_code(code)
    shared: Dict[str, str] = {}
    changed = []
    for n in SLOTS:
        p = (paths or {}).get(str(n)) or {}
        for field, key in (("sdtid", "RSA_SDTID"), ("zip", "RSA_ZIP")):
            if p.get(field) is None:
                continue
            v = str(p[field]).strip().strip('"')
            if "\n" in v or "\r" in v:
                raise ValueError("A path must be a single line.")
            if v and not os.path.isfile(v):
                raise ValueError(f"ID {n}: the file '{v}' was not found on this PC.")
            if v != _env(_k(n, key)):
                shared[_k(n, key)] = v
                changed.append(f"ID{n}.{field}")
    if not shared:
        return describe()
    if active() in SLOTS and any(k.startswith(f"ECLEAR_ID{active()}_") for k in shared):
        _guard_free()
    with _lock:
        _put(shared, {})
        _apply(active())
    _audit(who, "eclear.tokens", {"changed_fields": changed})
    return describe()


# ───────────────────────── lock of the other screens ─────────────────────────
def strip_managed(updates: dict) -> Tuple[dict, List[str]]:
    """For the three save paths (process Credentials, Short Allocation, Scheduler Connections): drop the managed keys while the
    switch is in charge. Returns (kept, dropped_names). A value that equals the current one is not 'dropped' (nothing to say)."""
    if not managed():
        return dict(updates or {}), []
    kept, dropped = {}, []
    for k, v in (updates or {}).items():
        if k in MANAGED_KEYS:
            if str(v).strip() != _env(k) and str(v).strip() != "":
                dropped.append(k)
            continue
        kept[k] = v
    return kept, dropped


# ───────────────────────── log / audit ─────────────────────────
def _log_event(kind: str, who: str, frm: int, to: int) -> None:
    try:
        raw = {}
        try:
            raw = json.loads(LOG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        ev = {"kind": kind, "by": who, "at": datetime.now().isoformat(timespec="seconds"), "from": frm, "to": to}
        hist = (raw.get("history") or [])[-49:] + [ev]
        tmp = LOG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"last": ev if kind == "switch" else raw.get("last", {}), "history": hist}), encoding="utf-8")
        os.replace(tmp, LOG_FILE)
    except OSError:
        pass


def _audit(who: str, action: str, after: dict) -> None:
    try:
        from core.scheduler import store
        store.audit(who or "console", action, {"id": None, "name": "MCX eclear ID"}, before=None, after=after)
    except Exception:
        pass


def _drop_status_cache() -> None:
    try:
        from core import tcs_status as _ts
        _ts._STATUS_CACHE.update(t=0.0, val=None)
    except Exception:
        pass
