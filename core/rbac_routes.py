"""
rbac_routes.py - /rbac/* : who am I, and the User & Access administration API.

These endpoints ALWAYS enforce (whatever RMS_RBAC_MODE says): an admin API that stopped checking in
'audit' or 'off' mode would let anybody grant themselves Super Admin.
Roles / permissions are NEVER taken from the request - the actor is rebuilt from the signed cookie + DB.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from core import auth as _auth
from core import rbac
from core import rbac_registry as REG

router = APIRouter(prefix="/rbac", tags=["rbac"])


def actor(request: Request):
    ident = request.scope.get("rbac_user")
    if ident is None:
        sess = _auth.read_session(request.cookies.get(_auth.COOKIE_NAME, ""))
        ident = rbac.get_identity(sess.get("sub")) if sess else None
    if not ident or not ident.get("active"):
        raise HTTPException(status_code=401, detail="Not signed in.")
    return ident


def need(module, action):
    def dep(request: Request, a=Depends(actor)):
        if not rbac.has_permission(a, module, action):
            rbac.audit(a["employee_id"], "DENIED", module=module, action=action, request=request)
            # areas the caller may not even see answer 404
            if not rbac.has_permission(a, module, "VIEW"):
                raise HTTPException(status_code=404, detail="Not found.")
            raise HTTPException(status_code=403, detail="You don't have permission to do this.")
        return a
    return dep


def _wrap(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except rbac.RbacError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=e.status)


# ---- me -----------------------------------------------------------------------------------------
@router.get("/me")
def me(a=Depends(actor)):
    return {"ok": True, "employee_id": a["employee_id"], "name": a["name"], "email": a.get("email"),
            "department": a.get("department"), "designation": a.get("designation"),
            "role": a["role_key"], "role_name": a["role_name"], "level": a["level"],
            "is_super": a["is_super"], "mode": rbac.mode(),
            "permissions": rbac.permission_map(a)}


@router.get("/check")
def check(path: str = "", method: str = "GET", a=Depends(actor)):
    """Side-effect-free 'may I call this?' probe (used by the UI for streaming endpoints that cannot show a
    JSON error). Never executes the endpoint."""
    from urllib.parse import urlparse, parse_qs
    u = urlparse(path)
    pipe = (parse_qs(u.query).get("pipe") or [""])[0]
    c = REG.classify(method.upper(), u.path, pipe)
    if c in (REG.PUBLIC, REG.AUTHED):
        return {"ok": True, "allowed": True}
    if c is None or c[0] == "*px*":
        return {"ok": True, "allowed": False, "module": None, "action": None}
    return {"ok": True, "allowed": rbac.has_permission(a, c[0], c[1]), "module": c[0], "action": c[1],
            "module_name": REG.MODULE_NAME.get(c[0])}


@router.get("/modules")
def modules(a=Depends(need("roles", "VIEW"))):
    return {"ok": True, "actions": REG.ACTIONS, "admin_only": sorted(REG.ADMIN_ONLY_MODULES),
            "modules": [{"key": m[0], "name": m[1], "group": m[2]} for m in REG.MODULES]}


# ---- users --------------------------------------------------------------------------------------
@router.get("/users")
def users(search: str = "", department: str = "", role: str = "", status: str = "",
          page: int = 1, page_size: int = 25, a=Depends(need("users", "VIEW"))):
    res = rbac.list_users(search, department, role, status, page, page_size)
    if not a["is_super"]:                     # an Admin does not see Super Admin accounts
        res["users"] = [u for u in res["users"] if u["role_key"] != "super_admin"]
    return {"ok": True, **res}


@router.get("/users/{eid}")
def user_detail(eid: str, a=Depends(need("users", "VIEW"))):
    r = _wrap(rbac.get_user, eid)
    if isinstance(r, JSONResponse):
        return r
    if r["role_key"] == "super_admin" and not a["is_super"]:
        raise HTTPException(status_code=404, detail="Not found.")
    return {"ok": True, "user": r}


@router.post("/users")
async def user_create(request: Request, a=Depends(need("users", "EDIT"))):
    data = await request.json()
    r = _wrap(rbac.create_user, a, data, request)
    return r if isinstance(r, JSONResponse) else {"ok": True, **r,
        "note": "Temporary password is shown once; the user must change it at first sign-in."}


@router.put("/users/{eid}")
async def user_update(eid: str, request: Request, a=Depends(need("users", "EDIT"))):
    data = await request.json()
    r = _wrap(rbac.update_user, a, eid, data, request)
    return r if isinstance(r, JSONResponse) else {"ok": True, "user": r}


@router.put("/users/{eid}/permissions")
async def user_perms(eid: str, request: Request, a=Depends(need("users", "MANAGE"))):
    data = await request.json()
    r = _wrap(rbac.set_user_overrides, a, eid, data.get("overrides", []), request)
    return r if isinstance(r, JSONResponse) else {"ok": True, "user": r}


@router.post("/users/{eid}/reset-password")
def user_reset(eid: str, request: Request, a=Depends(need("users", "EDIT"))):
    r = _wrap(rbac.reset_password, a, eid, request)
    return r if isinstance(r, JSONResponse) else {"ok": True, **r}


# ---- roles --------------------------------------------------------------------------------------
@router.get("/roles")
def roles(a=Depends(need("roles", "VIEW"))):
    out = rbac.list_roles()
    if not a["is_super"]:
        out = [r for r in out if r["level"] < a["level"]]       # an Admin only sees roles it may assign
    return {"ok": True, "roles": out}


@router.post("/roles")
async def role_create(request: Request, a=Depends(need("roles", "MANAGE"))):
    d = await request.json()
    r = _wrap(rbac.create_role, a, d.get("key"), d.get("name"), d.get("description"),
              d.get("level"), d.get("ceiling"), request)
    return r if isinstance(r, JSONResponse) else {"ok": True, "roles": r}


@router.put("/roles/{key}/permissions")
async def role_perms(key: str, request: Request, a=Depends(need("roles", "MANAGE"))):
    d = await request.json()
    r = _wrap(rbac.set_role_permissions, a, key, d.get("permissions", {}), request)
    return r if isinstance(r, JSONResponse) else {"ok": True, "roles": r}


# ---- audit --------------------------------------------------------------------------------------
@router.get("/audit")
def audit_log(event: str = "", actor_id: str = "", target: str = "", since: str = "", until: str = "",
              page: int = 1, page_size: int = 50, a=Depends(need("audit", "VIEW"))):
    hide = None if a["is_super"] else rbac.super_admin_ids()
    return {"ok": True, **rbac.query_audit(event or None, actor_id or None, target or None, since or None,
                                           until or None, page, page_size, hide_ids=hide)}
