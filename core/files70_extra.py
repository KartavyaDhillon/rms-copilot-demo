"""Extra files for the 76 FILES DOWNLOADER - NSE portal files added on screen (Scheduler > Portal Downloads >
"Add to the 76 FILES DOWNLOADER"). They are NOT scheduler processes: from the next run the downloader fetches them
into the same day folder as every other file (<day>\\<segment>\\<file>, unpacked from .gz) and counts them as "Extra files".

Store: <76 FILES DOWNLOADER>\\_extra_files.json   [{id, name, source, segment, folder, filename, optional}]
The file name may hold the date placeholders of Portal Downloads ({member}, {YYYYMMDD}, {DDMMYYYY} ...); they are filled
with the TRADE DATE of the downloader run (not "today").
"""
from __future__ import annotations

import datetime as dt
import json
import re
import tempfile
import threading
from pathlib import Path
from typing import Callable, List, Tuple

_LOCK = threading.RLock()
SEGMENT_FOLDERS = ("CM", "FO", "CO", "CD")


def _file() -> Path:
    from core import files70
    return files70.root() / "_extra_files.json"


def load() -> List[dict]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and x.get("id")]
    except Exception:
        return []


def _write(items: List[dict]):
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def clean(raw: dict) -> Tuple[List[str], dict]:
    """-> (errors, normalised entry). Same checks as a Portal Downloads job (name, segment, folder, file name, tokens)."""
    from core.scheduler import portal_jobs as pj
    r = raw or {}
    probe = {"name": r.get("name") or "extra", "source": r.get("source"), "segment": r.get("segment"),
             "folder": r.get("folder"), "filename": r.get("filename")}
    errs, j = pj.clean_job(probe, existing_id="extra")
    ent = {"id": "", "name": str(r.get("name") or "").strip() or j["filename"], "source": j["source"], "segment": j["segment"],
           "folder": j["folder"], "filename": j["filename"], "optional": pj._bool(r.get("optional"), False)}
    ent["id"] = pj.slug(ent["name"])
    return errs, ent


def save(raw: dict) -> dict:
    with _LOCK:
        errs, ent = clean(raw)
        items = load()
        dup = next((x for x in items if x["source"] == ent["source"] and x["segment"] == ent["segment"]
                    and x["folder"].lower() == ent["folder"].lower() and x["filename"].lower() == ent["filename"].lower()), None)
        if dup:
            errs.append(f"This file is already in the 76 FILES DOWNLOADER as “{dup['name']}”.")
        if any(x["name"].strip().lower() == ent["name"].lower() for x in items):
            errs.append("Another extra file already has this name.")
        if errs:
            raise ValueError("; ".join(errs))
        ids = {x["id"] for x in items}
        base, n = ent["id"], 2
        while ent["id"] in ids:
            ent["id"] = f"{base}_{n}"
            n += 1
        ent["added"] = dt.datetime.now().isoformat(timespec="seconds")
        _write(items + [ent])
    return ent


def delete(eid: str) -> dict:
    with _LOCK:
        items = load()
        gone = next((x for x in items if x["id"] == eid), None)
        if not gone:
            raise KeyError("Unknown extra file.")
        _write([x for x in items if x["id"] != eid])
    return gone


def plan_items(d: dt.date, member: str) -> List[dict]:
    """Plan items (same shape as files70.plan) of every extra file for trade date d."""
    from core.scheduler import portal_jobs as pj
    toks = pj.tokens_for(d, member)
    out = []
    for e in load():
        remote = pj.fill(e["filename"], toks)
        name = remote[:-3] if remote.lower().endswith(".gz") else remote
        seg = e["segment"]
        out.append({"group": "extra", "sub": seg if seg in SEGMENT_FOLDERS else seg, "name": name, "src": "extra",
                    "kind": e["source"], "seg": seg, "folder": e["folder"], "remote": remote,
                    "optional": bool(e.get("optional")), "extra_id": e["id"]})
    return out


def fetch(items: List[dict], base: Path, ctx) -> List[str]:
    """Download the extra files (member or common portal) -> names NSE does not have (yet)."""
    from core import files70
    from core.scheduler import nse
    missing = []
    with tempfile.TemporaryDirectory(prefix="f76x_") as tmp:
        for it in items:
            if ctx.cancelled:
                break
            try:
                p = nse.download(it["kind"], it["seg"], it["folder"], it["remote"], Path(tmp), ctx)
            except Exception as e:
                ctx.log(f"  ✗ {it['remote']}: {type(e).__name__}: {e}")
                missing.append(it["name"])
                continue
            if not p:
                ctx.log(f"  ✗ not on NSE (yet): {it['remote']}")
                missing.append(it["name"])
                continue
            try:
                size = files70._save_unpacked(p.read_bytes(), base / it["sub"] / it["name"])
                ctx.log(f"  ✓ {it['sub']}\\{it['name']} ({size:,} bytes)")
            except Exception as e:
                ctx.log(f"  ✗ {it['remote']}: could not unpack - {type(e).__name__}: {e}")
                missing.append(it["name"])
    return missing
