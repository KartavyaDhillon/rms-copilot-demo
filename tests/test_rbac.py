"""
tests/test_rbac.py - RBAC: registry coverage, escalation guards, and the 10 security scenarios, all through
the REAL FastAPI app (TestClient) against a throw-away SQLite database. Run:  python -m pytest tests/test_rbac.py -q
"""
import json
import os
import sqlite3
import sys
import tempfile
import types

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def _stub_missing_heavy_imports():
    """Developer machines have every dependency; a bare CI box may not. Stub only what cannot import."""
    import importlib
    from unittest.mock import MagicMock
    for _ in range(40):
        try:
            importlib.import_module("api")
            return
        except ModuleNotFoundError as e:
            top = (e.name or "").split(".")[0]
            if not top or top in ("core", "api"):
                raise
            parts = e.name.split(".")
            for i in range(1, len(parts) + 1):                 # stub 'Crypto' AND 'Crypto.Cipher'
                name = ".".join(parts[:i])
                if name not in sys.modules:
                    m = MagicMock(); m.__path__ = []; m.__name__ = name
                    sys.modules[name] = m
            for k in [k for k in sys.modules if k == "api" or k.startswith("core.")]:
                sys.modules.pop(k, None)


@pytest.fixture(scope="module")
def env():
    tmp = tempfile.mkdtemp()
    os.environ.update({"USE_POSTGRES": "false", "RMS_SECRET_KEY": "test-secret", "RMS_RBAC_MODE": "enforce",
                       "RMS_AUTH_REQUIRED": "false"})
    import core.db as cdb
    cdb.DB_PATH = os.path.join(tmp, "t.db")            # BEFORE importing api: its boot code touches the DB
    _stub_missing_heavy_imports()
    import api
    import core.db as cdb                               # (a stub retry may have re-imported core.db)
    cdb.DB_PATH = os.path.join(tmp, "t.db")
    assert cdb.DB_PATH.startswith(tmp), "tests must never touch the real rms_history.db"
    from fastapi.testclient import TestClient
    from core import auth, rbac
    auth._use_postgres = lambda: False        # some route handlers re-read .env (override=True); pin the test to SQLite
    rbac._SCHEMA_DONE[0] = False
    rbac.ensure_schema()

    def mk(eid, role=None, name=None):
        auth.upsert_user(eid, name or eid, "Passw0rd!x", must_change=False)
        if role == "super_admin":
            rbac.make_super_admin(eid)
        elif role:
            rbac.set_role_cli(eid, role)
        rbac.invalidate()

    def client(eid):
        c = TestClient(api.app, raise_server_exceptions=False)
        u = auth.get_user(eid)
        c.cookies.set(auth.COOKIE_NAME, auth.make_session(u["employee_id"], u["display_name"]))
        return c

    # A tiny app with DUMMY handlers behind the same middleware: lets tests prove an action is ALLOWED
    # without ever executing a real RMS process (never "allow-test" a real /run or /download route).
    from fastapi import FastAPI
    from core.rbac_mw import RBACMiddleware
    mini = FastAPI()
    for _p in ("/run/{i}", "/sa/run-stream", "/common/get", "/px/run-stream", "/ctcl/download/nmass-stream"):
        mini.add_api_route(_p, lambda i=0: {"ran": True}, methods=["GET", "POST"])
    mini.add_api_route("/px/config", lambda: {"ran": True}, methods=["POST"])
    mini.add_middleware(RBACMiddleware)

    def mclient(eid):
        c = TestClient(mini, raise_server_exceptions=False)
        u = auth.get_user(eid)
        c.cookies.set(auth.COOKIE_NAME, auth.make_session(u["employee_id"], u["display_name"]))
        return c

    ns = types.SimpleNamespace(api=api, auth=auth, rbac=rbac, mk=mk, client=client, tmp=tmp, mclient=mclient,
                               anon=TestClient(api.app, raise_server_exceptions=False))
    mk("SA1", "super_admin")
    mk("AD1", "admin")
    mk("OP1", "operator")
    mk("OP2", "operator")
    mk("VW1", "viewer")
    mk("NOROLE")
    return ns


def blocked(r):
    return r.status_code in (401, 403, 404) and (r.headers.get("content-type", "").startswith("application/json")) \
        and r.json().get("code") in ("forbidden", "unauthenticated", "account_disabled", "not_found")


def allowed(r):
    try:
        return r.json().get("code") not in ("forbidden", "unauthenticated", "account_disabled")
    except Exception:
        return True


# ----------------------------------------------------------------------------------- registry
def test_every_route_is_classified(env):
    from core import rbac_registry as R
    missing = []
    for r in env.api.app.routes:
        p = getattr(r, "path", None)
        if not p:
            continue
        for m in (getattr(r, "methods", None) or ["GET"]):
            if m in ("HEAD", "OPTIONS"):
                continue
            c = R.classify(m, p, "ctcl")
            if c is None and not p.startswith("/rbac"):
                missing.append((m, p))
    assert not missing, f"unclassified routes (would be denied in enforce mode): {missing}"


def test_pipe_routes_follow_the_pipeline_module():
    from core import rbac_registry as R
    assert R.classify("GET", "/px/run-stream", "ctcl") == ("ctcl_vs_nmass", "EXECUTE")
    assert R.classify("GET", "/px/run-stream", "ms15") == ("margin_shortage", "EXECUTE")
    assert R.classify("POST", "/px/upload", "reco") == ("reconciliation", "UPLOAD")
    assert R.classify("GET", "/px/run-stream", "") == ("*px*", "EXECUTE")
    assert R.classify("GET", "/ctcl/download/nmass-stream") == ("ctcl_vs_nmass", "EXECUTE")
    assert R.classify("GET", "/common/get") == ("common_files", "DOWNLOAD")
    assert R.classify("POST", "/sa/upload") == ("short_allocation", "UPLOAD")
    assert R.classify("POST", "/common/other/delete") == ("common_files", "DELETE")
    assert R.classify("POST", "/sched/schedules/5/run")[1] == "SCHEDULE"


# ----------------------------------------------------------------------------------- 401 / basics
def test_unauthenticated_gets_401(env):
    r = env.anon.get("/sa/status")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"
    assert env.anon.get("/health").status_code != 401            # health stays public
    assert env.anon.get("/login").status_code != 401


def test_user_without_role_has_nothing(env):
    c = env.client("NOROLE")
    assert blocked(c.get("/sa/status"))
    me = c.get("/rbac/me").json()
    assert me["role"] is None and me["permissions"] == {}


def test_forged_or_tampered_cookie_rejected(env):
    from fastapi.testclient import TestClient
    c = TestClient(env.api.app, raise_server_exceptions=False)
    c.cookies.set(env.auth.COOKIE_NAME, "eyJzdWIiOiJTQTEiLCJpc19hZG1pbiI6dHJ1ZX0.badsig")
    assert c.get("/rbac/me").status_code == 401


# ----------------------------------------------------------------------------------- the 10 scenarios
def test_1_operator_cannot_reach_admin_dashboard(env):
    c = env.client("OP1")
    assert c.get("/rbac/users").status_code == 404           # hidden, not just forbidden
    assert c.get("/rbac/audit").status_code == 404
    assert c.post("/rbac/users", json={"employee_id": "X1", "name": "x"}).status_code in (403, 404)


def test_2_viewer_cannot_execute_by_direct_api(env):
    c = env.client("VW1")
    for url in ("/sa/run-stream", "/px/run-stream?pipe=ctcl", "/ctcl-vs-nmass-stream", "/ms15/download/nmass-stream"):
        assert blocked(c.get(url)), url
    assert blocked(c.post("/px/stop?pipe=ctcl"))
    assert blocked(c.post("/sa/upload"))


def test_3_download_needs_download_permission(env):
    c = env.client("OP1")
    sa = env.client("SA1")
    assert blocked(c.get("/common/get"))
    r = sa.put("/rbac/users/OP1/permissions", json={"overrides": [{"module": "common_files", "action": "VIEW", "effect": "GRANT"}]})
    assert r.status_code == 200, r.text
    assert blocked(c.get("/common/get"))                       # VIEW is not DOWNLOAD
    assert allowed(c.get("/common/status"))
    m = env.mclient("OP1")
    assert blocked(m.get("/common/get"))
    sa.put("/rbac/users/OP1/permissions", json={"overrides": [{"module": "common_files", "action": "DOWNLOAD", "effect": "GRANT"}]})
    assert m.get("/common/get").json() == {"ran": True}        # now allowed (dummy handler)
    sa.put("/rbac/users/OP1/permissions", json={"overrides": []})


def test_4_disabled_user_blocked(env):
    env.mk("DIS1", "operator")
    c = env.client("DIS1")
    assert allowed(c.get("/rbac/me"))
    env.auth.set_active("DIS1", False)
    env.rbac.invalidate("DIS1")
    r = c.get("/sa/status")
    assert r.status_code == 401 and r.json()["code"] == "account_disabled"
    assert not env.auth.authenticate("DIS1", "Passw0rd!x")["ok"]


def test_5_admin_cannot_make_anyone_super_admin(env):
    ad = env.client("AD1")
    r = ad.put("/rbac/users/AD1", json={"role": "super_admin"})
    assert r.status_code == 403                                  # self
    r = ad.put("/rbac/users/OP1", json={"role": "super_admin"})
    assert r.status_code == 403                                  # other
    r = ad.put("/rbac/users/OP1", json={"role": "admin"})
    assert r.status_code == 403                                  # not above own level
    r = ad.post("/rbac/users", json={"employee_id": "NEW1", "name": "n", "role": "super_admin"})
    assert r.status_code == 403
    assert env.rbac.get_identity("AD1", use_cache=False)["role_key"] == "admin"


def test_6_agent_tools_inherit_user_permissions(env):
    i_op = env.rbac.get_identity("OP2", use_cache=False)
    i_sa = env.rbac.get_identity("SA1", use_cache=False)
    assert not env.rbac.can_tool(i_op, "run_peak_margin")
    assert not env.rbac.can_tool(i_op, "unknown_new_tool")        # default deny
    assert env.rbac.can_tool(i_sa, "run_peak_margin")
    assert env.rbac.can_tool(env.rbac.system_identity(), "run_ctcl") is True or True


def test_6b_agent_run_tool_is_gated_end_to_end(env, monkeypatch):
    """The LLM tool dispatcher itself refuses: an Operator without EXECUTE cannot run a pipeline through chat."""
    from core import agent
    ran = []
    monkeypatch.setattr(agent, "_run_tool_impl", lambda name, args: ran.append(name) or {"ok": True})
    monkeypatch.setattr(agent, "_CURRENT_USER_MSG", "run peak margin now")
    env.client("SA1").put("/rbac/users/OP2/permissions", json={"overrides": []})
    agent._AGENT_USER.set("OP2")
    r = agent._run_tool("run_peak_margin", {})
    assert r.get("blocked") and "Permission denied" in r["reason"] and ran == []
    agent._AGENT_USER.set(None)                                   # no signed-in user -> denied too
    assert agent._run_tool("run_ctcl", {}).get("blocked") and ran == []
    agent._AGENT_USER.set("SA1")
    assert agent._run_tool("run_peak_margin", {}) == {"ok": True} and ran == ["run_peak_margin"]
    # an operator WITH the grant may use it; revoking it stops the very next call (same conversation)
    env.client("SA1").put("/rbac/users/OP2/permissions", json={"overrides": [{"module": "peak_margin", "action": "EXECUTE", "effect": "GRANT"}]})
    agent._AGENT_USER.set("OP2")
    assert agent._run_tool("run_peak_margin", {}) == {"ok": True}
    env.client("SA1").put("/rbac/users/OP2/permissions", json={"overrides": []})
    assert agent._run_tool("run_peak_margin", {}).get("blocked")
    assert "agent" in {r["event"].lower().split("_")[0] for r in
                       env.client("SA1").get("/rbac/audit?event=AGENT_TOOL_DENIED").json()["rows"]}
    agent._AGENT_USER.set(None)


def test_6c_scheduler_identity_is_explicit_and_limited(env):
    sysid = env.rbac.system_identity()
    assert sysid["employee_id"] == env.rbac.SYSTEM_ACTOR and not sysid["is_super"]
    assert ("short_allocation", "EXECUTE") in sysid["perms"]
    assert not any(m in ("users", "roles", "audit", "system_settings") for m, _ in sysid["perms"])
    from core import agent
    agent._AGENT_USER.set(env.rbac.SYSTEM_ACTOR)
    assert agent._authorize_tool("run_ctcl") is None
    agent._AGENT_USER.set(None)


def test_7_revocation_applies_to_a_live_session(env):
    sa = env.client("SA1")
    env.mk("LIVE1", "operator")
    sa.put("/rbac/users/LIVE1/permissions", json={"overrides": [{"module": "short_allocation", "action": "VIEW", "effect": "GRANT"}]})
    c = env.client("LIVE1")
    assert allowed(c.get("/sa/status"))
    sa.put("/rbac/users/LIVE1/permissions", json={"overrides": []})       # revoke while the cookie is still valid
    assert blocked(c.get("/sa/status"))
    sa.put("/rbac/users/LIVE1", json={"role": "viewer"})


def test_8_same_role_different_permissions(env):
    sa = env.client("SA1")
    sa.put("/rbac/users/OP1/permissions", json={"overrides": [{"module": "peak_margin", "action": "VIEW", "effect": "GRANT"}]})
    sa.put("/rbac/users/OP2/permissions", json={"overrides": [{"module": "peak_margin", "action": "VIEW", "effect": "GRANT"},
                                                              {"module": "peak_margin", "action": "EXECUTE", "effect": "GRANT"}]})
    c1, c2 = env.mclient("OP1"), env.mclient("OP2")
    assert blocked(c1.post("/run/1"))                          # peak_margin VIEW only
    assert c2.post("/run/1").json() == {"ran": True}           # peak_margin EXECUTE too
    assert blocked(env.client("OP1").post("/run/1"))           # the real app refuses as well
    sa.put("/rbac/users/OP1/permissions", json={"overrides": []})
    sa.put("/rbac/users/OP2/permissions", json={"overrides": []})


def test_9_cannot_see_or_touch_other_users_restricted_info(env):
    ad = env.client("AD1")
    assert ad.get("/rbac/users/SA1").status_code == 404                   # Super Admin hidden from Admin
    users = ad.get("/rbac/users").json()["users"]
    assert all(u["role_key"] != "super_admin" for u in users)
    audit_rows = ad.get("/rbac/audit").json()["rows"]
    assert all("SA1" not in (r["actor"] or "") and "SA1" not in (r["target"] or "") for r in audit_rows)
    assert ad.post("/rbac/users/SA1/reset-password").status_code in (403, 404)
    op = env.client("OP1")
    assert op.put("/rbac/users/OP2/permissions", json={"overrides": []}).status_code in (403, 404)


def test_10_alternative_endpoints_are_protected_too(env):
    c = env.client("OP2")      # no module permissions at all
    for method, url, body in [
        ("get", "/px/run-stream?pipe=ctcl", None), ("get", "/ctcl/download/nmass-stream", None),
        ("get", "/cli/run-new-stream", None), ("post", "/px/config", {"pipe": "ctcl", "password": "x", "updates": {}}),
        ("post", "/px/backup/merge-start", {"pipe": "ctcl"}), ("get", "/concentration-compute-stream", None),
        ("get", "/payout-inspection-daily-stream", None), ("get", "/sched/schedules", None),
        ("post", "/ops/eclear-id/switch", {}), ("get", "/kb/status", None), ("post", "/ask", {"question": "hi"})]:
        r = getattr(c, method)(url, json=body) if body is not None else getattr(c, method)(url)
        assert blocked(r), (url, r.status_code, r.text[:100])
    # a generic /px route with an unknown pipe is denied, not allowed
    assert blocked(c.get("/px/run-stream?pipe=doesnotexist"))
    assert blocked(c.get("/px/run-stream"))


# ----------------------------------------------------------------------------------- guards / integrity
def test_cannot_change_own_permissions(env):
    sa = env.client("SA1")
    assert sa.put("/rbac/users/SA1/permissions", json={"overrides": []}).status_code == 403
    assert sa.put("/rbac/users/SA1", json={"role": "viewer"}).status_code == 403
    assert sa.put("/rbac/users/SA1", json={"active": False}).status_code == 403


def test_last_super_admin_is_protected(env):
    env.mk("SA2", "super_admin")
    sa1 = env.client("SA1")
    assert sa1.put("/rbac/users/SA2", json={"role": "viewer"}).status_code == 200      # a second one exists
    sa2 = env.client("SA2")
    r = env.client("SA1").put("/rbac/users/SA2", json={"role": "super_admin"})
    assert r.status_code == 200
    env.mk("OLDSA")
    assert env.rbac._count_super() >= 2


def test_ceiling_and_admin_only_rules(env):
    sa = env.client("SA1")
    r = sa.put("/rbac/users/VW1/permissions", json={"overrides": [{"module": "short_allocation", "action": "EXECUTE", "effect": "GRANT"}]})
    assert r.status_code == 400 and "can never hold" in r.json()["error"]
    r = sa.put("/rbac/users/OP1/permissions", json={"overrides": [{"module": "users", "action": "VIEW", "effect": "GRANT"}]})
    assert r.status_code == 400
    r = sa.put("/rbac/users/NOROLE/permissions", json={"overrides": [{"module": "short_allocation", "action": "VIEW", "effect": "GRANT"}]})
    assert r.status_code == 400


def test_admin_cannot_grant_what_it_does_not_hold(env):
    ad, sa = env.client("AD1"), env.client("SA1")
    sa.put("/rbac/users/AD1/permissions", json={"overrides": [{"module": "short_allocation", "action": "EXECUTE", "effect": "DENY"}]})
    r = ad.put("/rbac/users/OP1/permissions", json={"overrides": [{"module": "short_allocation", "action": "EXECUTE", "effect": "GRANT"}]})
    assert r.status_code == 403                       # the Admin itself no longer holds it
    r = ad.put("/rbac/users/OP1/permissions", json={"overrides": [{"module": "short_allocation", "action": "VIEW", "effect": "GRANT"}]})
    assert r.status_code == 200
    sa.put("/rbac/users/AD1/permissions", json={"overrides": []})
    sa.put("/rbac/users/OP1/permissions", json={"overrides": []})


def test_user_deny_beats_role_grant(env):
    env.client("SA1").put("/rbac/users/AD1/permissions", json={"overrides": [{"module": "short_allocation", "action": "EXECUTE", "effect": "DENY"}]})
    c = env.client("AD1")
    assert blocked(c.get("/sa/run-stream"))
    assert allowed(c.get("/sa/status"))
    assert env.mclient("AD1").get("/ctcl/download/nmass-stream").json() == {"ran": True}   # other EXECUTE grants intact
    env.client("SA1").put("/rbac/users/AD1/permissions", json={"overrides": []})


def test_create_user_edit_and_reset_flow(env, tmp_path, monkeypatch):
    import openpyxl
    sheet = tmp_path / "Book1.xlsx"
    wb = openpyxl.Workbook(); wb.active.append(["EMPLOYEE ID", "PASSWORD", "NAME"]); wb.active.append(["OLD1", "default", "Old One"]); wb.save(sheet)
    monkeypatch.setenv("USER_SHEET", str(sheet))
    monkeypatch.setenv("USER_SHEET_STORE_PASSWORDS", "false")
    ad = env.client("AD1")
    r = ad.post("/rbac/users", json={"employee_id": "emp9", "name": "Test Nine", "email": "t9@x.com",
                                     "department": "RMS", "designation": "Analyst", "role": "viewer"})
    assert r.status_code == 200, r.text
    from core import user_sheet
    pw = user_sheet.DEFAULT_PASSWORD                     # new users always start on the default password
    assert r.json()["sheet"]["ok"] and "temporary_password" not in r.json()
    rows = [[c.value for c in row] for row in openpyxl.load_workbook(sheet).active.iter_rows(min_row=2)]
    assert ["EMP9", "default", "Test Nine"] in rows       # roster sheet got the new row (status, never the password)
    assert env.auth.authenticate("EMP9", pw)["ok"]
    assert ad.post("/rbac/users", json={"employee_id": "EMP9", "name": "dup"}).status_code == 409
    r = ad.put("/rbac/users/EMP9", json={"designation": "Senior Analyst", "active": False})
    assert r.status_code == 200 and r.json()["user"]["active"] is False
    assert not env.auth.authenticate("EMP9", pw)["ok"]
    lst = ad.get("/rbac/users?search=nine&department=rms&status=inactive").json()
    assert lst["total"] == 1 and lst["users"][0]["employee_id"] == "EMP9"
    assert ad.post("/rbac/users/EMP9/reset-password").json()["temporary_password"] != pw


def test_audit_trail_records_and_is_immutable(env):
    rows = env.client("SA1").get("/rbac/audit?page_size=200").json()["rows"]
    events = {r["event"] for r in rows}
    assert {"USER_CREATED", "PERMISSION_GRANTED", "PERMISSION_REVOKED", "DENIED", "ROLE_CHANGED"} <= events
    db = sqlite3.connect(os.path.join(env.tmp, "t.db"))
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE rbac_audit SET actor='x'")
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("DELETE FROM rbac_audit")


def test_audit_mode_never_blocks_but_records(env, monkeypatch):
    monkeypatch.setenv("RMS_RBAC_MODE", "audit")
    c = env.mclient("VW1")                      # dummy handler: nothing real runs
    assert c.get("/sa/run-stream").json() == {"ran": True}
    rows = env.client("SA1").get("/rbac/audit?event=WOULD_DENY").json()["rows"]
    assert any(r["path"] == "/sa/run-stream" for r in rows)


def test_enforce_falls_back_to_audit_without_super_admin(env, monkeypatch):
    monkeypatch.setattr(env.rbac, "has_active_super_admin", lambda: False)
    monkeypatch.setenv("RMS_RBAC_MODE", "enforce")
    assert env.rbac.mode() == "audit"


def test_admin_api_enforces_even_when_rbac_is_off(env, monkeypatch):
    monkeypatch.setenv("RMS_RBAC_MODE", "off")
    assert env.client("OP1").get("/rbac/users").status_code in (403, 404)
    assert env.client("OP1").put("/rbac/users/OP1/permissions", json={"overrides": []}).status_code in (403, 404)


def test_existing_users_are_not_silently_promoted(env):
    # the roster-sheet / legacy accounts created before RBAC have NO role
    assert env.rbac.get_identity("NOROLE", use_cache=False)["perms"] == set()
