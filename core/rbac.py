"""
rbac.py - Role-Based Access Control for RMS Copilot
====================================================
Reuses the existing authentication (core/auth.py: employee-ID + bcrypt + signed cookie) and the
existing database connection (SQLite by default, PostgreSQL when USE_POSTGRES=true). Nothing here
creates a second login system.

MODEL
  role (Super Admin / Admin / Operator / Viewer / custom)  ->  baseline permissions
  per-user overrides: explicit GRANT / DENY on (module, action)
  effective = (role grants + user GRANTs) - user DENYs, clamped by the role's ceiling
  Super Admin = everything (still audited).

MODES  (.env RMS_RBAC_MODE)
  enforce (default) - deny with 401/403/404
  audit             - never blocks; records what WOULD have been denied (use to tune the matrix)
  off               - RBAC disabled (admin API still enforces its own checks)
  Safety: enforce silently drops to audit while no ACTIVE Super Admin exists, so a fresh deploy
  can never lock everybody out. Create the first one with:
      python tools\\manage_users.py superadmin <EMPLOYEE_ID>

SESSIONS: the cookie only proves WHO; role/permissions/active are read from the DB on every request
(2-second cache, cleared on every change), so a revoked or disabled user loses access immediately.
"""
import datetime
import json
import os
import secrets
import threading
import time

from core import auth as _auth
from core import rbac_registry as REG

SYSTEM_ACTOR = "system:scheduler"      # identity of scheduled / automated runs (never an employee)
_LOCK = threading.RLock()
_CACHE = {}                            # employee_id -> (expires_ts, identity|None)
_CACHE_TTL = 2.0
_SUPER_CACHE = [0.0, False]
_SCHEMA_DONE = [False]
_AUDIT_SEEN = {}                       # throttle for DENIED / WOULD_DENY rows


# ----------------------------------------------------------------------------- db helpers
def _pg():
    return _auth._use_postgres()


def _conn():
    return _auth._conn()


def _ph():
    return _auth._ph()


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _q(sql):
    """Write SQL with '?' placeholders; swap for '%s' on PostgreSQL."""
    return sql.replace("?", "%s") if _pg() else sql


def _exec(sql, params=(), fetch=None, commit=True):
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute(_q(sql), tuple(params))
        out = None
        if fetch == "one":
            out = cur.fetchone()
        elif fetch == "all":
            out = cur.fetchall()
        if commit:
            conn.commit()
        return out if fetch else cur.rowcount
    finally:
        conn.close()


# ----------------------------------------------------------------------------- schema / seed
def _ddl():
    pk = "SERIAL PRIMARY KEY" if _pg() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    return [
        f"""CREATE TABLE IF NOT EXISTS rbac_roles (
            id {pk}, role_key TEXT NOT NULL UNIQUE, name TEXT NOT NULL, description TEXT,
            level INTEGER NOT NULL DEFAULT 10, is_system INTEGER NOT NULL DEFAULT 0,
            ceiling TEXT, created_at TEXT)""",
        """CREATE TABLE IF NOT EXISTS rbac_modules (
            module_key TEXT PRIMARY KEY, name TEXT NOT NULL, module_group TEXT)""",
        """CREATE TABLE IF NOT EXISTS rbac_role_permissions (
            role_id INTEGER NOT NULL REFERENCES rbac_roles(id) ON DELETE CASCADE,
            module_key TEXT NOT NULL, action TEXT NOT NULL,
            UNIQUE (role_id, module_key, action))""",
        """CREATE TABLE IF NOT EXISTS rbac_user_permissions (
            employee_id TEXT NOT NULL REFERENCES app_users(employee_id) ON DELETE CASCADE,
            module_key TEXT NOT NULL, action TEXT NOT NULL, effect TEXT NOT NULL,
            granted_by TEXT, granted_at TEXT,
            UNIQUE (employee_id, module_key, action))""",
        f"""CREATE TABLE IF NOT EXISTS rbac_audit (
            id {pk}, ts TEXT NOT NULL, actor TEXT, actor_ip TEXT, event TEXT NOT NULL,
            target TEXT, module_key TEXT, action TEXT, old_value TEXT, new_value TEXT,
            method TEXT, path TEXT, user_agent TEXT, detail TEXT)""",
        "CREATE INDEX IF NOT EXISTS idx_rbac_user_perm_emp ON rbac_user_permissions(employee_id)",
        "CREATE INDEX IF NOT EXISTS idx_rbac_role_perm_role ON rbac_role_permissions(role_id)",
        "CREATE INDEX IF NOT EXISTS idx_rbac_audit_ts ON rbac_audit(ts)",
        "CREATE INDEX IF NOT EXISTS idx_rbac_audit_actor ON rbac_audit(actor)",
        "CREATE INDEX IF NOT EXISTS idx_rbac_audit_target ON rbac_audit(target)",
    ]


def _immutable_audit_triggers(cur):
    """The audit table can be appended to, never edited or deleted (not even by the app's own code)."""
    if _pg():
        cur.execute("""CREATE OR REPLACE FUNCTION rbac_audit_immutable() RETURNS trigger AS $$
                       BEGIN RAISE EXCEPTION 'rbac_audit is append-only'; END; $$ LANGUAGE plpgsql""")
        cur.execute("DROP TRIGGER IF EXISTS trg_rbac_audit_immutable ON rbac_audit")
        cur.execute("""CREATE TRIGGER trg_rbac_audit_immutable BEFORE UPDATE OR DELETE ON rbac_audit
                       FOR EACH ROW EXECUTE FUNCTION rbac_audit_immutable()""")
    else:
        for ev in ("UPDATE", "DELETE"):
            cur.execute(f"""CREATE TRIGGER IF NOT EXISTS trg_rbac_audit_no_{ev.lower()}
                            BEFORE {ev} ON rbac_audit
                            BEGIN SELECT RAISE(ABORT, 'rbac_audit is append-only'); END""")


def ensure_schema():
    """Idempotent; additive only (never drops or rewrites existing data). Safe on every boot."""
    with _LOCK:
        if _SCHEMA_DONE[0]:
            return
        conn = _conn()
        try:
            cur = conn.cursor()
            # the table the user columns live in may not exist yet on a brand-new database
            try:
                if _pg():
                    from core.db_postgres import setup_db
                    conn.commit(); setup_db()
                else:
                    from core.db import _init_db
                    _init_db()
            except Exception:
                pass
            for stmt in _ddl():
                cur.execute(stmt)
            for col, typ in (("email", "TEXT"), ("department", "TEXT"), ("designation", "TEXT"),
                             ("role_id", "INTEGER")):
                try:
                    if _pg():
                        cur.execute(f"ALTER TABLE app_users ADD COLUMN IF NOT EXISTS {col} {typ}")
                    else:
                        cur.execute(f"ALTER TABLE app_users ADD COLUMN {col} {typ}")
                except Exception:
                    if _pg():
                        conn.rollback()
            try:
                _immutable_audit_triggers(cur)
            except Exception as e:                    # pragma: no cover
                print(f"[rbac] audit trigger not installed: {type(e).__name__}: {e}", flush=True)
                if _pg():
                    conn.rollback()
            conn.commit()
        finally:
            conn.close()
        _seed()
        _SCHEMA_DONE[0] = True


def _seed():
    """Insert the default roles/modules/baseline permissions. Never overwrites later edits:
    role permissions are only seeded for a role that was just created."""
    for key, name, group in [(m[0], m[1], m[2]) for m in REG.MODULES]:
        if not _exec("SELECT 1 FROM rbac_modules WHERE module_key=?", (key,), fetch="one"):
            _exec("INSERT INTO rbac_modules (module_key,name,module_group) VALUES (?,?,?)", (key, name, group))
    baseline = REG.default_role_permissions()
    for key, name, desc, level, ceiling in REG.DEFAULT_ROLES:
        row = _exec("SELECT id FROM rbac_roles WHERE role_key=?", (key,), fetch="one")
        if row:
            continue
        _exec("INSERT INTO rbac_roles (role_key,name,description,level,is_system,ceiling,created_at) "
              "VALUES (?,?,?,?,1,?,?)", (key, name, desc, level, ",".join(ceiling) if ceiling else None, _now()))
        rid = _exec("SELECT id FROM rbac_roles WHERE role_key=?", (key,), fetch="one")[0]
        for m, acts in baseline.get(key, {}).items():
            for a in acts:
                _exec("INSERT INTO rbac_role_permissions (role_id,module_key,action) VALUES (?,?,?)", (rid, m, a))


# ----------------------------------------------------------------------------- mode
def has_active_super_admin():
    now = time.time()
    if now < _SUPER_CACHE[0]:
        return _SUPER_CACHE[1]
    try:
        ensure_schema()
        rows = _exec("SELECT u.is_active FROM app_users u JOIN rbac_roles r ON r.id=u.role_id "
                     "WHERE r.role_key='super_admin'", fetch="all") or []
        ok = any(bool(r[0]) for r in rows)
    except Exception as e:
        print(f"[rbac] super-admin check failed: {type(e).__name__}: {e}", flush=True)
        ok = False
    _SUPER_CACHE[0], _SUPER_CACHE[1] = now + 5.0, ok
    return ok


def mode():
    m = os.getenv("RMS_RBAC_MODE", "enforce").strip().lower()
    if m not in ("off", "audit", "enforce"):
        m = "enforce"
    if m == "enforce" and not has_active_super_admin():
        if not getattr(mode, "_warned", False):
            print("[rbac] WARNING: RMS_RBAC_MODE=enforce but there is no ACTIVE Super Admin - running in "
                  "AUDIT mode (nothing is blocked). Create one: python tools\\manage_users.py superadmin <EMP_ID>",
                  flush=True)
            mode._warned = True
        return "audit"
    return m


# ----------------------------------------------------------------------------- identity / permissions
def invalidate(employee_id=None):
    with _LOCK:
        if employee_id is None:
            _CACHE.clear()
        else:
            _CACHE.pop((employee_id or "").upper(), None)
        _SUPER_CACHE[0] = 0.0


def _role_by_id(rid):
    if rid is None:
        return None
    r = _exec("SELECT id, role_key, name, level, ceiling FROM rbac_roles WHERE id=?", (rid,), fetch="one")
    if not r:
        return None
    return {"id": r[0], "key": r[1], "name": r[2], "level": int(r[3] or 0),
            "ceiling": [a for a in (r[4] or "").split(",") if a] or None}


def _role_by_key(key):
    r = _exec("SELECT id FROM rbac_roles WHERE role_key=?", ((key or "").strip(),), fetch="one")
    return _role_by_id(r[0]) if r else None


def _build_identity(eid):
    row = _exec("SELECT employee_id, display_name, is_active, role_id, email, department, designation "
                "FROM app_users WHERE UPPER(employee_id)=?", ((eid or "").upper(),), fetch="one")
    if not row:
        return None
    role = _role_by_id(row[3])
    ident = {"employee_id": row[0], "name": row[1], "active": bool(row[2]), "email": row[4],
             "department": row[5], "designation": row[6],
             "role_key": role["key"] if role else None, "role_name": role["name"] if role else None,
             "level": role["level"] if role else 0, "is_super": bool(role and role["key"] == "super_admin"),
             "perms": set()}
    if not ident["active"] or not role:
        return ident
    if ident["is_super"]:
        ident["perms"] = {(m, a) for m in REG.MODULE_KEYS for a in REG.ACTIONS}
        return ident
    perms = {(r[0], r[1]) for r in _exec("SELECT module_key, action FROM rbac_role_permissions WHERE role_id=?",
                                          (role["id"],), fetch="all") or []}
    for m, a, eff in _exec("SELECT module_key, action, effect FROM rbac_user_permissions WHERE employee_id=?",
                           (row[0],), fetch="all") or []:
        if eff == "GRANT":
            perms.add((m, a))
        elif eff == "DENY":
            perms.discard((m, a))
    # a user-level DENY must beat a role-level grant too
    for m, a, eff in _exec("SELECT module_key, action, effect FROM rbac_user_permissions WHERE employee_id=? "
                           "AND effect='DENY'", (row[0],), fetch="all") or []:
        perms.discard((m, a))
    ceil = role["ceiling"]
    perms = {(m, a) for (m, a) in perms
             if REG.is_valid_pair(m, a) and (ceil is None or a in ceil)
             and not (m in REG.ADMIN_ONLY_MODULES and role["level"] < 80)}
    ident["perms"] = perms
    return ident


def get_identity(employee_id, use_cache=True):
    """Fresh identity (role + effective permissions) for an employee, or None if the account is unknown."""
    key = (employee_id or "").upper()
    if not key:
        return None
    now = time.time()
    if use_cache:
        hit = _CACHE.get(key)
        if hit and hit[0] > now:
            return hit[1]
    ensure_schema()
    ident = _build_identity(key)
    with _LOCK:
        _CACHE[key] = (now + _CACHE_TTL, ident)
    return ident


def identity_from_request(request_or_scope_cookie):
    """Signed session cookie -> fresh identity. (Role/permissions never come from the cookie.)"""
    sess = _auth.read_session(request_or_scope_cookie)
    if not sess:
        return None
    return get_identity(sess.get("sub"))


def has_permission(identity, module, action):
    if not identity or not identity.get("active"):
        return False
    return (module, action) in identity["perms"]


def permission_map(identity):
    """{module: [actions]} for the frontend."""
    out = {}
    for m, a in sorted(identity["perms"]):
        out.setdefault(m, []).append(a)
    for m in out:
        out[m].sort(key=REG.ACTIONS.index)
    return out


def can_tool(identity, tool_name):
    """AI-agent tool gate. Unknown tool -> denied (default deny)."""
    need = REG.AGENT_TOOL_PERMISSION.get(tool_name)
    if need is None:
        return False
    if identity and identity.get("employee_id") == SYSTEM_ACTOR:
        return True
    return has_permission(identity, *need)


def system_identity():
    """Automated runs (scheduler tick, auto-runs) are not an employee: explicit, fixed identity."""
    return {"employee_id": SYSTEM_ACTOR, "name": "Scheduler (system)", "active": True, "is_super": False,
            "role_key": "system", "role_name": "System", "level": 0,
            "perms": {(m, a) for m in REG.MODULE_KEYS if m not in REG.ADMIN_ONLY_MODULES
                      for a in ("VIEW", "EXECUTE", "DOWNLOAD", "UPLOAD", "SCHEDULE")}}


# ----------------------------------------------------------------------------- audit
def audit(actor, event, target=None, module=None, action=None, old=None, new=None, request=None,
          detail=None, throttle=0):
    """Append-only audit row. Never raises (auditing must not break the request)."""
    try:
        if throttle:
            k = (actor, event, module, action, target, detail)
            now = time.time()
            if _AUDIT_SEEN.get(k, 0) > now - throttle:
                return
            _AUDIT_SEEN[k] = now
            if len(_AUDIT_SEEN) > 5000:
                _AUDIT_SEEN.clear()
        ip = ua = method = path = None
        if request is not None:
            try:
                ip = request.client.host if request.client else None
                ua = request.headers.get("user-agent")
                method, path = request.method, request.url.path
            except Exception:
                pass
        ensure_schema()
        _exec("INSERT INTO rbac_audit (ts,actor,actor_ip,event,target,module_key,action,old_value,new_value,"
              "method,path,user_agent,detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (_now(), actor, ip, event, target, module, action,
               None if old is None else json.dumps(old, default=str),
               None if new is None else json.dumps(new, default=str), method, path,
               (ua or "")[:200], detail))
    except Exception as e:
        print(f"[rbac] audit write failed: {type(e).__name__}: {e}", flush=True)


def audit_scope(actor, event, scope, module=None, action=None, detail=None, throttle=60):
    """Audit from the ASGI middleware (only a scope, no Request object)."""
    try:
        ip = (scope.get("client") or [None])[0]
        hdr = {k.decode().lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        ensure_schema()
        k = (actor, event, module, action, scope.get("path"))
        now = time.time()
        if _AUDIT_SEEN.get(k, 0) > now - throttle:
            return
        _AUDIT_SEEN[k] = now
        _exec("INSERT INTO rbac_audit (ts,actor,actor_ip,event,target,module_key,action,method,path,user_agent,detail) "
              "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (_now(), actor, ip, event, None, module, action, scope.get("method"), scope.get("path"),
               hdr.get("user-agent", "")[:200], detail))
    except Exception as e:
        print(f"[rbac] audit write failed: {type(e).__name__}: {e}", flush=True)


def super_admin_ids():
    return [r[0] for r in (_exec("SELECT u.employee_id FROM app_users u JOIN rbac_roles r ON r.id=u.role_id "
                                 "WHERE r.role_key='super_admin'", fetch="all") or [])]


def query_audit(event=None, actor=None, target=None, since=None, until=None, page=1, page_size=50, hide_ids=None):
    ensure_schema()
    where, p = [], []
    if hide_ids:      # an Admin does not see rows about Super Admins
        ph = ",".join("?" * len(hide_ids))
        where.append(f"COALESCE(actor,'') NOT IN ({ph}) AND COALESCE(target,'') NOT IN ({ph})")
        p += list(hide_ids) + list(hide_ids)
    for col, v in (("event", event), ("actor", actor), ("target", target)):
        if v:
            where.append(f"{col}=?"); p.append(v)
    if since:
        where.append("ts>=?"); p.append(since)
    if until:
        where.append("ts<=?"); p.append(until)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = _exec(f"SELECT COUNT(*) FROM rbac_audit{w}", p, fetch="one")[0]
    page, page_size = max(1, int(page)), max(1, min(200, int(page_size)))
    rows = _exec(f"SELECT id,ts,actor,actor_ip,event,target,module_key,action,old_value,new_value,method,path,detail "
                 f"FROM rbac_audit{w} ORDER BY id DESC LIMIT ? OFFSET ?", p + [page_size, (page - 1) * page_size],
                 fetch="all") or []
    keys = ["id", "ts", "actor", "ip", "event", "target", "module", "action", "old", "new", "method", "path", "detail"]
    return {"total": int(total), "page": page, "page_size": page_size, "rows": [dict(zip(keys, r)) for r in rows]}


# ----------------------------------------------------------------------------- errors
class RbacError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _need_actor(actor):
    if not actor or not actor.get("active"):
        raise RbacError("Not signed in.", 401)


def _target(eid):
    t = get_identity(eid, use_cache=False)
    if not t:
        raise RbacError("No such user.", 404)
    return t


def _can_modify(actor, target, what, allow_self=False):
    """Escalation guards for every write on another account."""
    _need_actor(actor)
    if actor["employee_id"].upper() == target["employee_id"].upper() and not allow_self:
        raise RbacError("You cannot change your own role, permissions or status.", 403)
    if actor["is_super"]:
        return
    if target["is_super"]:
        raise RbacError("Only a Super Admin can modify a Super Admin.", 403)
    if actor["level"] <= target["level"]:
        raise RbacError("You cannot modify an account at or above your own level.", 403)


def _count_super(exclude=None):
    rows = _exec("SELECT u.employee_id, u.is_active FROM app_users u JOIN rbac_roles r ON r.id=u.role_id "
                 "WHERE r.role_key='super_admin'", fetch="all") or []
    return sum(1 for r in rows if bool(r[1]) and (r[0] or "").upper() != (exclude or "").upper())


# ----------------------------------------------------------------------------- users
USER_COLS = "employee_id, display_name, email, department, designation, role_id, is_active, last_login_at, " \
            "is_admin, must_change, created_at"


def _user_row(r, roles):
    role = roles.get(r[5])
    return {"employee_id": r[0], "name": r[1], "username": r[0], "email": r[2], "department": r[3],
            "designation": r[4], "role_key": role["key"] if role else None,
            "role_name": role["name"] if role else None, "active": bool(r[6]), "last_login": r[7],
            "legacy_admin": bool(r[8]), "must_change": bool(r[9]), "created_at": r[10]}


def _roles_map():
    rows = _exec("SELECT id, role_key, name, level, ceiling FROM rbac_roles", fetch="all") or []
    return {r[0]: {"id": r[0], "key": r[1], "name": r[2], "level": int(r[3] or 0)} for r in rows}


def list_users(search="", department="", role="", status="", page=1, page_size=25):
    ensure_schema()
    where, p = [], []
    if search:
        s = f"%{search.strip().lower()}%"
        where.append("(LOWER(employee_id) LIKE ? OR LOWER(display_name) LIKE ? OR LOWER(COALESCE(email,'')) LIKE ?)")
        p += [s, s, s]
    if department:
        where.append("LOWER(COALESCE(department,''))=?"); p.append(department.strip().lower())
    if role == "none":
        where.append("role_id IS NULL")
    elif role:
        r = _role_by_key(role)
        where.append("role_id=?"); p.append(r["id"] if r else -1)
    if status in ("active", "inactive"):
        where.append("is_active=?"); p.append((1 if status == "active" else 0) if not _pg() else status == "active")
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = _exec(f"SELECT COUNT(*) FROM app_users{w}", p, fetch="one")[0]
    page, page_size = max(1, int(page)), max(1, min(200, int(page_size)))
    rows = _exec(f"SELECT {USER_COLS} FROM app_users{w} ORDER BY employee_id LIMIT ? OFFSET ?",
                 p + [page_size, (page - 1) * page_size], fetch="all") or []
    roles = _roles_map()
    users = []
    for r in rows:
        u = _user_row(r, roles)
        ident = get_identity(r[0])
        pm = permission_map(ident) if ident else {}
        u["permission_count"] = sum(len(v) for v in pm.values())
        u["permissions"] = pm
        users.append(u)
    deps = [d[0] for d in (_exec("SELECT DISTINCT department FROM app_users WHERE department IS NOT NULL "
                                 "AND department<>'' ORDER BY department", fetch="all") or [])]
    return {"total": int(total), "page": page, "page_size": page_size, "users": users, "departments": deps}


def get_user(eid):
    ensure_schema()
    r = _exec(f"SELECT {USER_COLS} FROM app_users WHERE UPPER(employee_id)=?", ((eid or "").upper(),), fetch="one")
    if not r:
        raise RbacError("No such user.", 404)
    u = _user_row(r, _roles_map())
    ident = get_identity(r[0], use_cache=False)
    u["permissions"] = permission_map(ident) if ident else {}
    ov = _exec("SELECT module_key, action, effect FROM rbac_user_permissions WHERE employee_id=?", (r[0],),
               fetch="all") or []
    u["overrides"] = [{"module": a, "action": b, "effect": c} for a, b, c in ov]
    return u


def _check_fields(email):
    if email and ("@" not in email or len(email) > 200):
        raise RbacError("Invalid email address.", 400)


def create_user(actor, data, request=None):
    ensure_schema()
    _need_actor(actor)
    if not (actor["is_super"] or has_permission(actor, "users", "EDIT")):
        raise RbacError("You do not have permission to create users.", 403)
    eid = (data.get("employee_id") or data.get("username") or "").strip().upper()
    name = (data.get("name") or "").strip()
    if not eid or not name:
        raise RbacError("Employee ID and full name are required.", 400)
    if _exec("SELECT 1 FROM app_users WHERE UPPER(employee_id)=?", (eid,), fetch="one"):
        raise RbacError("A user with this employee ID already exists.", 409)
    _check_fields(data.get("email"))
    role = _role_by_key(data["role"]) if data.get("role") else None
    if data.get("role") and not role:
        raise RbacError("Unknown role.", 400)
    if role and not actor["is_super"] and role["level"] >= actor["level"]:
        raise RbacError("You can only assign roles below your own level.", 403)
    from core import user_sheet as _sheet
    pw = _sheet.DEFAULT_PASSWORD          # same default as roster-sheet accounts; must change at first login
    _auth.upsert_user(eid, name, pw, must_change=True)
    _exec("UPDATE app_users SET email=?, department=?, designation=?, role_id=? WHERE UPPER(employee_id)=?",
          (data.get("email"), data.get("department"), data.get("designation"), role["id"] if role else None, eid))
    if "active" in data and not data["active"]:
        _auth.set_active(eid, False)
    invalidate(eid)
    audit(actor["employee_id"], "USER_CREATED", target=eid, new={"name": name, "role": role["key"] if role else None,
          "department": data.get("department"), "designation": data.get("designation")}, request=request)
    if data.get("permissions"):
        set_user_overrides(actor, eid, data["permissions"], request=request)
    sheet = _sheet.add_user(eid, name)
    audit(actor["employee_id"], "USER_SHEET_ADD", target=eid, new={"ok": bool(sheet.get("ok")), "error": sheet.get("error")}, request=request)
    return {"employee_id": eid, "default_password": True, "sheet": sheet}


def update_user(actor, eid, data, request=None):
    ensure_schema()
    t = _target(eid)
    # profile fields of someone else need users:EDIT; role / active need the stricter guards
    _need_actor(actor)
    if not (actor["is_super"] or has_permission(actor, "users", "EDIT")):
        raise RbacError("You do not have permission to edit users.", 403)
    is_self = actor["employee_id"].upper() == t["employee_id"].upper()
    sensitive = ("role" in data) or ("active" in data)
    if is_self and sensitive:
        raise RbacError("You cannot change your own role or status.", 403)
    if not is_self:
        _can_modify(actor, t, "edit")
    old = {k: t.get(k) for k in ("name", "email", "department", "designation")}
    old["role"], old["active"] = t["role_key"], t["active"]
    _check_fields(data.get("email"))
    sets, params = [], []
    for col, key in (("display_name", "name"), ("email", "email"), ("department", "department"),
                     ("designation", "designation")):
        if key in data and data[key] is not None:
            sets.append(f"{col}=?"); params.append(str(data[key]).strip())
    new_role = None
    if "role" in data:
        new_role = _role_by_key(data["role"]) if data["role"] else None
        if data["role"] and not new_role:
            raise RbacError("Unknown role.", 400)
        if new_role and not actor["is_super"] and new_role["level"] >= actor["level"]:
            raise RbacError("You can only assign roles below your own level.", 403)
        if new_role and new_role["key"] == "super_admin" and not actor["is_super"]:
            raise RbacError("Only a Super Admin can create a Super Admin.", 403)
        if t["is_super"] and (not new_role or new_role["key"] != "super_admin") \
                and _count_super(exclude=t["employee_id"]) == 0:
            raise RbacError("This is the last active Super Admin and cannot be demoted.", 409)
        sets.append("role_id=?"); params.append(new_role["id"] if new_role else None)
    if sets:
        _exec(f"UPDATE app_users SET {', '.join(sets)} WHERE UPPER(employee_id)=?", params + [t["employee_id"].upper()])
    if "active" in data:
        if not data["active"] and t["is_super"] and _count_super(exclude=t["employee_id"]) == 0:
            raise RbacError("This is the last active Super Admin and cannot be deactivated.", 409)
        _auth.set_active(t["employee_id"], bool(data["active"]))
    invalidate(t["employee_id"])
    fresh = get_identity(t["employee_id"], use_cache=False)
    new = {"name": fresh["name"], "email": fresh["email"], "department": fresh["department"],
           "designation": fresh["designation"], "role": fresh["role_key"], "active": fresh["active"]}
    if old["role"] != new["role"]:
        audit(actor["employee_id"], "ROLE_CHANGED", target=t["employee_id"], old=old["role"], new=new["role"], request=request)
    if old["active"] != new["active"]:
        audit(actor["employee_id"], "ACCOUNT_ACTIVATED" if new["active"] else "ACCOUNT_DEACTIVATED",
              target=t["employee_id"], old=old["active"], new=new["active"], request=request)
    if any(old[k] != new[k] for k in ("name", "email", "department", "designation")):
        audit(actor["employee_id"], "USER_UPDATED", target=t["employee_id"], old=old, new=new, request=request)
    return get_user(t["employee_id"])


def set_user_overrides(actor, eid, overrides, request=None):
    """Replace the user's individual GRANT/DENY list. overrides: [{module, action, effect}]"""
    ensure_schema()
    t = _target(eid)
    _can_modify(actor, t, "permissions")
    if not (actor["is_super"] or has_permission(actor, "users", "MANAGE")):
        raise RbacError("You do not have permission to manage user permissions.", 403)
    role = _role_by_key(t["role_key"]) if t["role_key"] else None
    clean = {}
    for o in overrides or []:
        m, a, eff = o.get("module"), (o.get("action") or "").upper(), (o.get("effect") or "GRANT").upper()
        if not REG.is_valid_pair(m, a) or eff not in ("GRANT", "DENY"):
            raise RbacError(f"Invalid permission: {m}/{a}/{eff}", 400)
        if eff == "GRANT":
            if role is None:
                raise RbacError("Assign a role first - a user without a role cannot receive permissions.", 400)
            if role["ceiling"] is not None and a not in role["ceiling"]:
                raise RbacError(f"The {role['name']} role can never hold {a}.", 400)
            if m in REG.ADMIN_ONLY_MODULES and role["level"] < 80:
                raise RbacError(f"{REG.MODULE_NAME[m]} is restricted to Admin / Super Admin roles.", 400)
            if not actor["is_super"] and not has_permission(actor, m, a):
                raise RbacError(f"You cannot grant {a} on {REG.MODULE_NAME[m]}: you do not hold it yourself.", 403)
        clean[(m, a)] = eff
    before = {f"{m}:{a}": e for m, a, e in (_exec("SELECT module_key, action, effect FROM rbac_user_permissions "
                                                    "WHERE employee_id=?", (t["employee_id"],), fetch="all") or [])}
    _exec("DELETE FROM rbac_user_permissions WHERE employee_id=?", (t["employee_id"],))
    for (m, a), eff in clean.items():
        _exec("INSERT INTO rbac_user_permissions (employee_id,module_key,action,effect,granted_by,granted_at) "
              "VALUES (?,?,?,?,?,?)", (t["employee_id"], m, a, eff, actor["employee_id"], _now()))
    after = {f"{m}:{a}": e for (m, a), e in clean.items()}
    invalidate(t["employee_id"])
    for k in sorted(set(before) | set(after)):
        if before.get(k) != after.get(k):
            m, a = k.split(":")
            ev = "PERMISSION_GRANTED" if after.get(k) == "GRANT" else "PERMISSION_REVOKED"
            audit(actor["employee_id"], ev, target=t["employee_id"], module=m, action=a,
                  old=before.get(k), new=after.get(k), request=request)
    return get_user(t["employee_id"])


def reset_password(actor, eid, request=None):
    t = _target(eid)
    _can_modify(actor, t, "reset password")
    if not (actor["is_super"] or has_permission(actor, "users", "EDIT")):
        raise RbacError("You do not have permission to reset passwords.", 403)
    pw = _temp_password()
    _auth.upsert_user(t["employee_id"], t["name"], pw, must_change=True)
    audit(actor["employee_id"], "PASSWORD_RESET", target=t["employee_id"], request=request)
    return {"employee_id": t["employee_id"], "temporary_password": pw}


def _temp_password(n=12):
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n)) + secrets.choice("@#$%")


# ----------------------------------------------------------------------------- roles
def list_roles():
    ensure_schema()
    out = []
    for r in _exec("SELECT id, role_key, name, description, level, is_system, ceiling FROM rbac_roles ORDER BY level DESC",
                   fetch="all") or []:
        perms = {}
        for m, a in _exec("SELECT module_key, action FROM rbac_role_permissions WHERE role_id=?", (r[0],), fetch="all") or []:
            perms.setdefault(m, []).append(a)
        n = _exec("SELECT COUNT(*) FROM app_users WHERE role_id=?", (r[0],), fetch="one")[0]
        out.append({"key": r[1], "name": r[2], "description": r[3], "level": int(r[4] or 0),
                    "system": bool(r[5]), "ceiling": [a for a in (r[6] or "").split(",") if a] or None,
                    "permissions": perms, "users": int(n)})
    return out


def create_role(actor, key, name, description, level, ceiling, request=None):
    _need_actor(actor)
    if not actor["is_super"]:
        raise RbacError("Only a Super Admin can create roles.", 403)
    key = (key or "").strip().lower().replace(" ", "_")
    if not key or not name:
        raise RbacError("Role key and name are required.", 400)
    if _role_by_key(key):
        raise RbacError("A role with this key already exists.", 409)
    level = int(level or 20)
    if level >= 100:
        raise RbacError("Custom roles must be below Super Admin.", 400)
    ceil = [a.upper() for a in (ceiling or [])]
    if any(a not in REG.ACTIONS for a in ceil):
        raise RbacError("Invalid action in ceiling.", 400)
    _exec("INSERT INTO rbac_roles (role_key,name,description,level,is_system,ceiling,created_at) VALUES (?,?,?,?,0,?,?)",
          (key, name.strip(), description, level, ",".join(ceil) if ceil else None, _now()))
    audit(actor["employee_id"], "ROLE_CREATED", target=key, new={"name": name, "level": level, "ceiling": ceil}, request=request)
    return list_roles()


def set_role_permissions(actor, role_key, permissions, request=None):
    """permissions: {module: [actions]} - replaces the role's baseline. Super Admin only."""
    _need_actor(actor)
    if not actor["is_super"]:
        raise RbacError("Only a Super Admin can change role permissions.", 403)
    role = _role_by_key(role_key)
    if not role:
        raise RbacError("No such role.", 404)
    if role["key"] == "super_admin":
        raise RbacError("The Super Admin role is fixed.", 400)
    before = {}
    for m, a in _exec("SELECT module_key, action FROM rbac_role_permissions WHERE role_id=?", (role["id"],), fetch="all") or []:
        before.setdefault(m, []).append(a)
    pairs = []
    for m, acts in (permissions or {}).items():
        for a in acts:
            a = a.upper()
            if not REG.is_valid_pair(m, a):
                raise RbacError(f"Invalid permission {m}/{a}", 400)
            if role["ceiling"] is not None and a not in role["ceiling"]:
                raise RbacError(f"The {role['name']} role can never hold {a}.", 400)
            if m in REG.ADMIN_ONLY_MODULES and role["level"] < 80:
                raise RbacError(f"{REG.MODULE_NAME[m]} is restricted to Admin / Super Admin roles.", 400)
            pairs.append((m, a))
    _exec("DELETE FROM rbac_role_permissions WHERE role_id=?", (role["id"],))
    for m, a in pairs:
        _exec("INSERT INTO rbac_role_permissions (role_id,module_key,action) VALUES (?,?,?)", (role["id"], m, a))
    invalidate()
    after = {}
    for m, a in pairs:
        after.setdefault(m, []).append(a)
    audit(actor["employee_id"], "ROLE_PERMISSIONS_CHANGED", target=role["key"], old=before, new=after, request=request)
    return list_roles()


# ----------------------------------------------------------------------------- bootstrap (CLI)
def make_super_admin(employee_id, name=None, password=None):
    """Called by tools/manage_users.py (on the server, by someone with server access). No password is
    stored in code; either the account already exists, or a password is generated/typed and shown once."""
    ensure_schema()
    eid = (employee_id or "").strip().upper()
    u = _auth.get_user(eid)
    created_pw = None
    if not u:
        created_pw = password or _temp_password()
        _auth.upsert_user(eid, name or eid, created_pw, must_change=True)
    role = _role_by_key("super_admin")
    _exec("UPDATE app_users SET role_id=? WHERE UPPER(employee_id)=?", (role["id"], eid))
    _auth.set_active(eid, True)
    invalidate()
    audit("cli", "SUPER_ADMIN_SET", target=eid, new={"role": "super_admin"}, detail="tools/manage_users.py")
    return {"employee_id": eid, "created": bool(created_pw), "password": created_pw}


def set_role_cli(employee_id, role_key):
    ensure_schema()
    role = _role_by_key(role_key) if role_key not in (None, "", "none") else None
    if role_key not in (None, "", "none") and not role:
        raise RbacError("Unknown role.", 400)
    n = _exec("UPDATE app_users SET role_id=? WHERE UPPER(employee_id)=?",
              (role["id"] if role else None, (employee_id or "").strip().upper()))
    invalidate()
    audit("cli", "ROLE_CHANGED", target=(employee_id or "").upper(), new=role["key"] if role else None,
          detail="tools/manage_users.py")
    return n
