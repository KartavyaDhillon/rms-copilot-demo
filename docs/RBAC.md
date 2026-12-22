# RMS Copilot - Role-Based Access Control (RBAC)

Enforced **on the server for every request** (all ~500 routes, the streaming endpoints, the AI agent). The
screens only reflect it. Reuses the existing sign-in (employee ID + bcrypt + signed cookie) and the existing
database (SQLite, or PostgreSQL when `USE_POSTGRES=true`).

## 1. How it works

* **Role** gives a baseline: Super Admin, Admin, Operator, Viewer (more can be added).
* **Permission** = *module* x *action*. Actions: `VIEW EXECUTE DOWNLOAD UPLOAD EDIT DELETE SCHEDULE MANAGE APPROVE`.
  Modules are the Process Center cards / URL areas (Short Allocation, Peak Margin, CTCL vs NMASS, Common Files, Scheduler ... ~45).
* **Per-user override**: an administrator can GRANT or DENY any module/action for one person. Same role, different permissions is normal.
  `effective = (role + user GRANTs) - user DENYs`, clamped by the role's *ceiling* (a Viewer can never hold EXECUTE; Users/Roles/Audit/System Settings are Admin/Super Admin only).
* The cookie only says **who**. Role, permissions and "is the account active" are read from the DB on **every** request (2-second cache cleared on every change), so revoking access or disabling an account works on a session that is already open.
* **Modes** (`.env`): `RMS_RBAC_MODE=enforce` (default) | `audit` (never blocks, records `WOULD_DENY`) | `off`.
  `enforce` automatically behaves as `audit` while **no active Super Admin exists**, so a fresh deploy can never lock everyone out.
  The `/rbac/*` administration API enforces its own rules in every mode.

### Responses
`401` not signed in (`code: unauthenticated`) or account disabled (`account_disabled`) - `403 forbidden` no permission (message names the module/action) -
`404` for administration areas the person may not even see - unmapped route in enforce mode -> `403` (default deny).

## 2. Default roles

| Role | Level | Baseline | Can ever hold |
|---|---|---|---|
| Super Admin | 100 | everything, not limited | everything |
| Admin | 80 | VIEW/EXECUTE/DOWNLOAD/UPLOAD/EDIT/SCHEDULE/APPROVE on all process modules; users VIEW/EDIT/MANAGE; audit VIEW; roles VIEW; system settings VIEW | everything except Super Admin powers |
| Operator | 40 | dashboard VIEW, Work Tracker VIEW/EDIT; **everything else is assigned per user** | VIEW EXECUTE DOWNLOAD UPLOAD EDIT SCHEDULE APPROVE (never MANAGE; never Users/Roles/Audit/System Settings) |
| Viewer | 10 | dashboard VIEW | VIEW only |

Guard rules (server-side): nobody can change **their own** role/permissions/status; an Admin can only act on accounts **below** their level,
can only assign roles below their own, can only grant permissions they themselves hold, never touches a Super Admin; the **last active Super Admin cannot be demoted or disabled**;
only a Super Admin edits roles, creates roles or makes Super Admins. Existing users get **no role** (zero access) - nobody is promoted silently.

## 3. First Super Admin and daily administration

```
python tools\manage_users.py superadmin M0214478        (on the server; existing account keeps its password)
python tools\manage_users.py role M0214483 operator     (CLI alternative: admin | operator | viewer | none)
python tools\manage_users.py roles
```
No password is stored in code; for a brand-new account a random one is printed once. Then restart the server, sign in, open
**User & Access** (bottom of the left menu):

1. **Users** tab > *+ New user* (name, employee ID/username, email, department, designation, role, status) or *Edit*.
2. In the dialog the **permission matrix** shows the role's baseline (grey), *extra for this user* (green) and *removed for this user* (red). Tick/untick, **Save**. Takes effect on the person's next request.
3. *Reset password* gives a one-time temporary password (the person must change it at first sign-in).
4. **Roles** tab (Super Admin): edit a role's baseline. **Audit log** tab: every change and every refusal.

**Before turning enforcement on for everyone:** `RMS_RBAC_MODE=audit` in `.env`, restart, let the team work a normal day, read `WOULD_DENY` rows in the audit tab, fix the matrix,
then remove the line (default = enforce). Break-glass: set `RMS_RBAC_MODE=audit` (or `off`) in `.env` and restart; `manage_users.py` always works.

## 4. Database (created automatically, additive only)

| Table | Purpose |
|---|---|
| `app_users` (+ `email, department, designation, role_id`) | existing table, 4 columns added |
| `rbac_roles` | role_key (unique), name, level, ceiling, is_system |
| `rbac_modules` | catalogue of modules (seeded from `core/rbac_registry.py`) |
| `rbac_role_permissions` | (role_id, module_key, action) unique, FK -> roles |
| `rbac_user_permissions` | (employee_id, module_key, action) unique, effect GRANT/DENY, FK -> app_users |
| `rbac_audit` | **append-only** (DB triggers reject UPDATE/DELETE): actor, ip, event, target, module, action, old/new, method, path, user-agent, timestamp |

Audit events: `USER_CREATED USER_UPDATED ROLE_CHANGED ACCOUNT_ACTIVATED/DEACTIVATED PERMISSION_GRANTED/REVOKED PASSWORD_RESET ROLE_CREATED ROLE_PERMISSIONS_CHANGED SUPER_ADMIN_SET DENIED WOULD_DENY AGENT_TOOL_DENIED UNMAPPED_ROUTE`.

## 5. New API (`/rbac/*`, file `core/rbac_routes.py`)

`GET /rbac/me` - `GET /rbac/check?path=&method=` (side-effect-free "may I?") - `GET /rbac/modules` - `GET|POST /rbac/users` - `GET|PUT /rbac/users/{id}` -
`PUT /rbac/users/{id}/permissions` - `POST /rbac/users/{id}/reset-password` - `GET|POST /rbac/roles` - `PUT /rbac/roles/{key}/permissions` - `GET /rbac/audit`.

## 6. Modified existing code

| File | Change |
|---|---|
| `api.py` | RBAC middleware + router added at the **end** (outermost middleware); `/agent` and `/agent-chat-stream` pass the signed-in user to the agent; Process Center iframe also loads `rbac.js` / `process-rbac.js` (injected at serve time) |
| `core/agent.py`, `core/agent_run.py` | `run_agent_chat(..., user=)`; every tool call (incl. rescued "leaked" calls) goes through `_authorize_tool()`; tools the user lacks are not offered to the model |
| `tools/manage_users.py` | `superadmin`, `role`, `roles` commands |
| `platform/index.html`, `platform/js/app.js` | User & Access nav item/page, route guard, `rbac.js`, `access.css` |
| scheduler | unchanged - it calls functions directly (never the HTTP API). `/sched/*` routes require `scheduler` permissions; `core.rbac.system_identity()` (`system:scheduler`) is the explicit identity for automated actions |

New files: `core/rbac.py` (engine) `core/rbac_registry.py` (modules + URL->permission rules) `core/rbac_mw.py` (enforcement) `core/rbac_routes.py` (admin API)
`platform/js/rbac.js` `platform/js/process-rbac.js` `platform/js/pages/access.js` `platform/css/access.css` `tests/test_rbac.py`.

## 7. Add a new module / workflow

1. Add a row to `MODULES` in `core/rbac_registry.py` (key, name, group, URL prefixes). If it is a `/px` pipeline add it to `PIPE_MODULE` and `PIPE` in `platform/js/rbac.js`.
2. If the generic rules misread an action (see `infer_action`), add an `OVERRIDES` entry.
3. `python -m pytest tests/test_rbac.py` - `test_every_route_is_classified` **fails if any route is unmapped**.
4. It appears in the matrix automatically; assign it to people from the dashboard. For a new AI tool add it to `AGENT_TOOL_PERMISSION`.

## 8. Known limits

* The embedded Process Center (legacy `dashboard.html`) hides **pipeline cards** and blocks run/stop/config buttons per permission; the small KPI tiles that have their own scripts are not hidden individually - their actions are still refused by the server with a clear message.
* Existing per-run ownership rules (`_can_stop`: starter or admin may Stop a run) are kept and applied **in addition** to the EXECUTE permission.
* The roster sheet (`Book1.xlsx`) still auto-creates accounts at boot with its default password; those accounts have **no role** until you assign one.
* `Access-Control-Allow-Origin: *` (CORS) is unchanged - consider restricting it to your own hostname.
