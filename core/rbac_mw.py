"""
rbac_mw.py - the enforcement point. A pure ASGI middleware, so it sees EVERY request (all ~500 routes,
SSE streams, static files, routers added later) without touching each route.

Per request: classify (method, path, ?pipe=) -> (module, action) via core/rbac_registry.py, load the
signed-in user's CURRENT permissions from the database, allow or deny.

  not signed in            -> 401 (browser page navigation -> redirect to /login)
  account disabled/removed -> 401 {"code": "account_disabled"}
  no permission            -> 403 {"code": "forbidden"}   (404 for admin-only areas the user may not even see)
  route not in the registry-> 403 in enforce mode (default deny; the coverage test prevents this in practice)

RMS_RBAC_MODE=audit never blocks (records WOULD_DENY); =off disables this middleware.
The /rbac/* admin API is NOT governed by the mode: it always enforces its own checks.
"""
import json
from urllib.parse import parse_qs

from starlette.responses import JSONResponse, RedirectResponse

from core import auth as _auth
from core import rbac
from core import rbac_registry as REG

_BODY_LIMIT = 1_000_000


def _cookie(scope, name):
    for k, v in scope.get("headers", []):
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                n, _, val = part.strip().partition("=")
                if n == name:
                    return val
    return ""


def _header(scope, name):
    n = name.lower().encode()
    for k, v in scope.get("headers", []):
        if k == n:
            return v.decode("latin-1")
    return ""


class RBACMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") == "OPTIONS":
            return await self.app(scope, receive, send)
        try:
            verdict, receive2 = await self._decide(scope, receive)
        except Exception as e:                                  # a bug here must be loud and CLOSED when enforcing
            print(f"[rbac] middleware error: {type(e).__name__}: {e}", flush=True)
            verdict, receive2 = (("deny", 403, "forbidden", "Access check failed.")
                                 if rbac.mode() == "enforce" else ("allow",)), receive
        if verdict[0] == "allow":
            return await self.app(scope, receive2, send)
        if verdict[0] == "redirect":
            return await RedirectResponse("/login", status_code=302)(scope, receive2, send)
        status, code, msg = verdict[1], verdict[2], verdict[3]
        extra = verdict[4] if len(verdict) > 4 else {}
        resp = JSONResponse({"ok": False, "error": msg, "code": code, "login": "/login" if status == 401 else None,
                             **extra}, status_code=status)
        return await resp(scope, receive2, send)

    async def _decide(self, scope, receive):
        md = rbac.mode()
        path, method = scope.get("path", "/"), scope.get("method", "GET")
        if md == "off":
            return ("allow",), receive
        q = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
        pipe = (q.get("pipe") or [""])[0]
        cls = REG.classify(method, path, pipe)
        if cls == REG.PUBLIC:
            return ("allow",), receive

        # identity: the cookie proves WHO; everything else comes from the DB, fresh
        token = _cookie(scope, _auth.COOKIE_NAME)
        sess = _auth.read_session(token) if token else None
        ident = rbac.get_identity(sess.get("sub")) if sess else None
        enforcing = (md == "enforce")

        if not sess:
            if not enforcing:
                return ("allow",), receive
            wants_html = "text/html" in _header(scope, "accept") and method == "GET"
            return (("redirect",) if wants_html else ("deny", 401, "unauthenticated", "Not signed in.")), receive
        if not ident or not ident["active"]:
            if not enforcing:
                return ("allow",), receive
            return ("deny", 401, "account_disabled", "This account is disabled or no longer exists."), receive

        scope["rbac_user"] = ident
        if cls == REG.AUTHED or (isinstance(path, str) and path.startswith("/rbac/")):
            return ("allow",), receive

        receive2 = receive
        if isinstance(cls, tuple) and cls[0] == "*px*":
            pipe2, receive2 = await self._pipe_from_body(scope, receive, method)
            module = REG.PIPE_MODULE.get((pipe2 or "").strip().lower())
            cls = (module, cls[1]) if module else None

        if cls is None:
            rbac.audit_scope(ident["employee_id"], "UNMAPPED_ROUTE", scope, detail=f"{method} {path}", throttle=300)
            return (("deny", 403, "forbidden", "This endpoint is not available.") if enforcing else ("allow",)), receive2

        module, action = cls
        if rbac.has_permission(ident, module, action):
            return ("allow",), receive2
        rbac.audit_scope(ident["employee_id"], "DENIED" if enforcing else "WOULD_DENY", scope, module=module,
                         action=action, detail=f"{method} {path}", throttle=30)
        if not enforcing:
            return ("allow",), receive2
        if module in REG.ADMIN_ONLY_MODULES and not rbac.has_permission(ident, module, "VIEW"):
            return ("deny", 404, "not_found", "Not found."), receive2
        return ("deny", 403, "forbidden",
                f"You don't have permission to {action.lower()} {REG.MODULE_NAME.get(module, module)}.",
                {"module": module, "action": action}), receive2

    @staticmethod
    async def _pipe_from_body(scope, receive, method):
        """Generic /px routes with a JSON body carry the pipeline name inside it. Buffer the (small) body,
        read `pipe`, and replay the same bytes to the real handler."""
        if method not in ("POST", "PUT", "PATCH") or "json" not in _header(scope, "content-type").lower():
            return "", receive
        msgs, size, more = [], 0, True
        while more:
            m = await receive()
            msgs.append(m)
            size += len(m.get("body", b""))
            more = m.get("more_body", False)
            if size > _BODY_LIMIT:
                break
        pipe = ""
        try:
            body = b"".join(m.get("body", b"") for m in msgs)
            data = json.loads(body.decode("utf-8")) if body else {}
            pipe = str(data.get("pipe", "")) if isinstance(data, dict) else ""
        except Exception:
            pass
        it = iter(msgs)

        async def replay():
            try:
                return next(it)
            except StopIteration:
                return await receive()
        return pipe, replay
