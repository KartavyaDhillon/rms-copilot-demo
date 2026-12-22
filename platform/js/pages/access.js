/* pages/access.js - User & Access Management (users, permission matrix, roles, audit).
   Everything here is a view over /rbac/* ; the server decides what each administrator may do. */
(function () {
  window.RMS = window.RMS || {};
  const $ = RMS.$, esc = RMS.esc;
  const ACTIONS = ["VIEW", "EXECUTE", "DOWNLOAD", "UPLOAD", "EDIT", "DELETE", "SCHEDULE", "MANAGE", "APPROVE"];
  const S = { tab: "users", q: "", dept: "", role: "", status: "", page: 1, size: 20, mods: null, roles: null, depts: [] };

  async function j(url, opts) {
    const r = await fetch(url, Object.assign({ credentials: "same-origin", headers: { "Content-Type": "application/json" } }, opts || {}));
    let b = {}; try { b = await r.json(); } catch (e) { /* non-json */ }
    if (!r.ok || b.ok === false) throw new Error(b.error || b.detail || ("HTTP " + r.status));
    return b;
  }
  const mejs = () => (RMS.perm && RMS.perm.me) || {};
  const isSuper = () => !!mejs().is_super;
  const can = (m, a) => (RMS.perm ? RMS.perm.can(m, a) : true) || isSuper();

  /* ---------- shell ---------- */
  function shell(el) {
    const tabs = [["users", "Users"], ["roles", "Roles"], ["audit", "Audit log"]]
      .filter(([k]) => k !== "audit" || can("audit", "VIEW"));
    el.innerHTML =
      '<div class="card" style="padding:0">' +
      '<div class="acc-tabs">' + tabs.map(([k, n]) => '<button data-t="' + k + '" class="' + (S.tab === k ? "on" : "") + '">' + n + "</button>").join("") + "</div>" +
      '<div id="accBody" style="padding:16px 18px"></div></div>';
    el.querySelectorAll(".acc-tabs button").forEach((b) => (b.onclick = () => { S.tab = b.dataset.t; shell(el); render(el); }));
  }

  async function ensureMeta() {
    if (!S.mods) { const m = await j("/rbac/modules"); S.mods = m; }
    if (!S.roles) { S.roles = (await j("/rbac/roles")).roles; }
  }

  function render(el) {
    const body = $("#accBody", el);
    body.innerHTML = '<div class="card-sub">Loading…</div>';
    (S.tab === "users" ? usersTab : S.tab === "roles" ? rolesTab : auditTab)(el, body).catch((e) => {
      body.innerHTML = '<div class="card-sub" style="color:var(--err)">' + esc(e.message) + "</div>";
    });
  }

  /* ---------- users ---------- */
  async function usersTab(el, body) {
    await ensureMeta();
    const qs = new URLSearchParams({ search: S.q, department: S.dept, role: S.role, status: S.status, page: S.page, page_size: S.size });
    const d = await j("/rbac/users?" + qs);
    S.depts = d.departments || [];
    const pages = Math.max(1, Math.ceil(d.total / d.page_size));
    const roleOpts = '<option value="">All roles</option><option value="none"' + (S.role === "none" ? " selected" : "") + ">No role</option>" +
      S.roles.map((r) => '<option value="' + r.key + '"' + (S.role === r.key ? " selected" : "") + ">" + esc(r.name) + "</option>").join("");
    body.innerHTML =
      '<div class="acc-bar">' +
      '<input class="f-input" id="aq" placeholder="Search name, ID or email" value="' + esc(S.q) + '">' +
      '<select class="f-input" id="ad"><option value="">All departments</option>' + S.depts.map((x) => '<option' + (S.dept.toLowerCase() === x.toLowerCase() ? " selected" : "") + ">" + esc(x) + "</option>").join("") + "</select>" +
      '<select class="f-input" id="ar">' + roleOpts + "</select>" +
      '<select class="f-input" id="as"><option value="">Active + inactive</option><option value="active"' + (S.status === "active" ? " selected" : "") + '>Active</option><option value="inactive"' + (S.status === "inactive" ? " selected" : "") + ">Inactive</option></select>" +
      '<span style="flex:1"></span>' +
      (can("users", "EDIT") ? '<button class="btn primary" id="aNew">+ New user</button>' : "") + "</div>" +
      '<div class="acc-wrap"><table class="acc-tbl"><thead><tr><th>Employee</th><th>Username</th><th>Email</th><th>Department</th><th>Designation</th><th>Role</th><th>Status</th><th>Last login</th><th>Permissions</th><th></th></tr></thead><tbody>' +
      (d.users.length ? d.users.map((u) =>
        "<tr><td><b>" + esc(u.name) + "</b></td><td class='mono'>" + esc(u.username) + "</td><td>" + esc(u.email || "—") + "</td><td>" + esc(u.department || "—") + "</td><td>" + esc(u.designation || "—") + "</td>" +
        "<td>" + (u.role_name ? '<span class="badge info">' + esc(u.role_name) + "</span>" : '<span class="badge warn">No role</span>' + (u.legacy_admin ? ' <span class="badge dim" title="Was an admin before access control">was admin</span>' : "")) + "</td>" +
        '<td><span class="badge ' + (u.active ? "ok" : "err") + '">' + (u.active ? "Active" : "Inactive") + "</span></td>" +
        "<td>" + (u.last_login ? esc(RMS.fmtAgo(u.last_login)) : "never") + "</td>" +
        '<td title="' + esc(permSummary(u.permissions)) + '">' + (u.role_key === "super_admin" ? "All" : u.permission_count + " grants") + "</td>" +
        '<td><button class="btn sm" data-eid="' + esc(u.employee_id) + '">Edit</button></td></tr>').join("")
        : '<tr><td colspan="10" class="card-sub" style="padding:18px">No users match.</td></tr>') +
      "</tbody></table></div>" +
      '<div class="acc-pager"><span class="card-sub">' + d.total + " user(s) · page " + d.page + " of " + pages + "</span><span>" +
      '<button class="btn sm" id="aPrev"' + (d.page <= 1 ? " disabled" : "") + '>‹ Prev</button> <button class="btn sm" id="aNext"' + (d.page >= pages ? " disabled" : "") + ">Next ›</button></span></div>";
    let t; const again = () => { clearTimeout(t); t = setTimeout(() => { S.page = 1; render(el); }, 350); };
    $("#aq", body).oninput = (e) => { S.q = e.target.value; again(); };
    $("#ad", body).onchange = (e) => { S.dept = e.target.value; S.page = 1; render(el); };
    $("#ar", body).onchange = (e) => { S.role = e.target.value; S.page = 1; render(el); };
    $("#as", body).onchange = (e) => { S.status = e.target.value; S.page = 1; render(el); };
    $("#aPrev", body).onclick = () => { S.page = Math.max(1, S.page - 1); render(el); };
    $("#aNext", body).onclick = () => { S.page += 1; render(el); };
    const nu = $("#aNew", body); if (nu) nu.onclick = () => userDialog(el, null);
    body.querySelectorAll("button[data-eid]").forEach((b) => (b.onclick = () => userDialog(el, b.dataset.eid)));
  }
  function permSummary(pm) {
    return Object.keys(pm || {}).map((m) => m + ": " + pm[m].join("/")).join("\n") || "none";
  }

  /* ---------- create / edit user ---------- */
  async function userDialog(el, eid) {
    await ensureMeta();
    let u = { employee_id: "", name: "", email: "", department: "", designation: "", role_key: "", active: true, overrides: [], permissions: {} };
    if (eid) u = (await j("/rbac/users/" + encodeURIComponent(eid))).user;
    const isNew = !eid, self = !isNew && mejs().employee_id && mejs().employee_id.toUpperCase() === eid.toUpperCase();
    const canPerm = can("users", "MANAGE") && !self;
    const roleSel = '<option value="">— no role —</option>' + S.roles.map((r) => '<option value="' + r.key + '"' + (u.role_key === r.key ? " selected" : "") + ">" + esc(r.name) + "</option>").join("") +
      (isSuper() ? "" : "");
    const close = RMS.modal(isNew ? "New user" : "Edit " + u.name,
      '<div class="acc-form">' +
      field("Employee ID / username", '<input class="f-input" id="uf_id" ' + (isNew ? "" : "disabled ") + 'value="' + esc(u.employee_id) + '">') +
      field("Full name", '<input class="f-input" id="uf_name" value="' + esc(u.name) + '">') +
      field("Email", '<input class="f-input" id="uf_email" value="' + esc(u.email || "") + '">') +
      field("Department", '<input class="f-input" id="uf_dept" list="uf_depts" value="' + esc(u.department || "") + '"><datalist id="uf_depts">' + S.depts.map((x) => "<option>" + esc(x) + "</option>").join("") + "</datalist>") +
      field("Designation", '<input class="f-input" id="uf_desig" value="' + esc(u.designation || "") + '">') +
      field("Role", '<select class="f-input" id="uf_role" ' + (self ? "disabled" : "") + ">" + roleSel + "</select>") +
      field("Account status", '<label class="acc-sw"><input type="checkbox" id="uf_active" ' + (u.active ? "checked" : "") + (self ? " disabled" : "") + "> Active</label>") +
      "</div>" +
      (canPerm ? '<div class="sec-head" style="margin:14px 2px 6px"><h3>Permissions for this person</h3><span>Role baseline is ticked grey; add or remove for this user only</span></div><div id="uf_matrix"></div>' : (self ? '<div class="card-sub" style="margin-top:10px">You cannot change your own role or permissions.</div>' : "")) +
      '<div class="acc-actions">' +
      '<span id="uf_msg" class="card-sub"></span><span style="flex:1"></span>' +
      (!isNew && can("users", "EDIT") && !self ? '<button class="btn" id="uf_reset">Reset password</button>' : "") +
      '<button class="btn ghost" id="uf_cancel">Cancel</button><button class="btn primary" id="uf_save">' + (isNew ? "Create user" : "Save") + "</button></div>",
      { width: 980 });
    const msg = (t, err) => { const m = $("#uf_msg"); m.textContent = t; m.style.color = err ? "var(--err)" : "var(--ok)"; };
    let matrix = null;
    const roleKey = () => $("#uf_role").value;
    if (canPerm) {
      const draw = () => { matrix = permMatrix($("#uf_matrix"), roleBaseline(roleKey()), u.overrides || [], roleCeiling(roleKey()), roleLevel(roleKey()), !!roleKey()); };
      draw();
      $("#uf_role").onchange = draw;
    }
    $("#uf_cancel").onclick = close;
    const rs = $("#uf_reset"); if (rs) rs.onclick = async () => {
      try { const r = await j("/rbac/users/" + encodeURIComponent(eid) + "/reset-password", { method: "POST" }); showSecret(r.employee_id, r.temporary_password); } catch (e) { msg(e.message, true); }
    };
    $("#uf_save").onclick = async () => {
      const saveBtn = $("#uf_save"); if (saveBtn.disabled) return;
      saveBtn.disabled = true;
      const data ={ name: $("#uf_name").value.trim(), email: $("#uf_email").value.trim(), department: $("#uf_dept").value.trim(), designation: $("#uf_desig").value.trim() };
      if (!self) { data.role = roleKey() || null; data.active = $("#uf_active").checked; }
      try {
        if (isNew) {
          data.employee_id = $("#uf_id").value.trim();
          if (matrix) data.permissions = matrix.value();
          const r = await j("/rbac/users", { method: "POST", body: JSON.stringify(data) });
          close(); render(el);
          const sh = r.sheet || {};
          doneBox("User created", data.name + " (" + r.employee_id + ") can sign in with the default password and must change it at first login. " +
            (sh.ok ? "Added to the roster sheet." : "Roster sheet NOT updated: " + (sh.error || "unknown reason") + "."));
        } else {
          await j("/rbac/users/" + encodeURIComponent(eid), { method: "PUT", body: JSON.stringify(data) });
          if (matrix) await j("/rbac/users/" + encodeURIComponent(eid) + "/permissions", { method: "PUT", body: JSON.stringify({ overrides: matrix.value() }) });
          close(); render(el);
          doneBox("Saved successfully", u.name + " (" + eid + ") was updated. The new role and permissions apply on their next request.");
        }
      } catch (e) {
        saveBtn.disabled = false;
        msg(e.message, true);
        RMS.toast("err", "Could not save", e.message);
      }
    };
  }
  /* small confirmation popup that closes itself after a few seconds (or on OK) */
  function doneBox(title, text) {
    const close = RMS.modal(title,
      '<div style="display:flex;gap:12px;align-items:flex-start;padding:4px 2px"><span style="font-size:26px;color:var(--ok)">✓</span>' +
      '<div style="font-size:13.5px;line-height:1.55">' + esc(text) + "</div></div>" +
      '<div class="acc-actions"><span style="flex:1"></span><button class="btn primary" id="dn_ok">OK</button></div>', { width: 440 });
    const b = $("#dn_ok"); if (b) b.onclick = close;
    RMS.toast("ok", title, "");
    setTimeout(close, 4000);
  }
  const field = (l, h) => '<label class="acc-f"><span>' + l + "</span>" + h + "</label>";
  function roleBaseline(k) { const r = (S.roles || []).find((x) => x.key === k); return r ? r.permissions || {} : {}; }
  function roleCeiling(k) { const r = (S.roles || []).find((x) => x.key === k); return r ? r.ceiling : null; }
  function roleLevel(k) { const r = (S.roles || []).find((x) => x.key === k); return r ? r.level : 0; }
  function showSecret(eid, pw) {
    RMS.modal("Temporary password for " + eid,
      '<div style="font-size:13px;margin-bottom:10px">Give this to the employee now. It is shown <b>once</b> and cannot be retrieved later (only reset). They must change it at first sign-in.</div>' +
      '<div class="mono" style="font-size:20px;padding:12px;border:1px dashed var(--line-2);border-radius:10px;text-align:center;user-select:all">' + esc(pw) + "</div>", { width: 460 });
  }

  /* ---------- permission matrix (module x action) ----------
     base      = {module:[actions]} the role gives
     overrides = [{module,action,effect}] current per-user exceptions
     Cell state: inherited (role)  /  granted (extra for this user)  /  denied (removed for this user)  /  blocked (role can never hold it) */
  function permMatrix(host, base, overrides, ceiling, level, hasRole) {
    if (hasRole === undefined) hasRole = true;
    const adminOnly = new Set(S.mods.admin_only);
    const ov = {}; (overrides || []).forEach((o) => (ov[o.module + ":" + o.action] = o.effect));
    const groups = {}; S.mods.modules.forEach((m) => (groups[m.group] = (groups[m.group] || []).concat(m)));
    Object.keys(groups).forEach((g) => groups[g].sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" })));   // A-Z inside each group
    const isOn = (m, a) => { const k = m + ":" + a; if (ov[k] === "DENY") return false; if (ov[k] === "GRANT") return true; return (base[m] || []).indexOf(a) >= 0; };
    const blocked = (m, a) => (ceiling && ceiling.indexOf(a) < 0) || (adminOnly.has(m) && level < 80);
    host.innerHTML = '<input type="search" class="acc-mx-search" placeholder="Search process / module name..." style="width:100%;margin:0 0 8px;padding:9px 12px;border-radius:10px;border:1px solid var(--line-2);background:transparent;color:inherit">' +
      '<div class="acc-wrap" style="max-height:340px;overflow:auto"><table class="acc-tbl acc-mx"><thead><tr><th>Module</th>' + ACTIONS.map((a) => "<th>" + a.charAt(0) + a.slice(1).toLowerCase() + "</th>").join("") + "<th>Tick all in this row</th></tr></thead><tbody>" +
      Object.keys(groups).map((g) => '<tr class="grp" data-grp="' + esc(g) + '"><td colspan="' + (ACTIONS.length + 2) + '">' + esc(g) + "</td></tr>" + groups[g].map((m) =>
        '<tr data-row="' + esc(g) + '" data-name="' + esc((m.name + " " + m.key).toLowerCase()) + '"><td>' + esc(m.name) + "</td>" + ACTIONS.map((a) => {
          const b = blocked(m.key, a), on = isOn(m.key, a), inh = (base[m.key] || []).indexOf(a) >= 0, k = m.key + ":" + a;
          const st = b ? "blk" : (ov[k] === "GRANT" ? "grant" : ov[k] === "DENY" ? "deny" : inh ? "inh" : "");
          return '<td class="c ' + st + '"><input type="checkbox" data-k="' + k + '" ' + (on ? "checked " : "") + (b ? "disabled" : "") + "></td>";
        }).join("") + '<td class="c" style="white-space:nowrap">' +
          '<button type="button" class="btn" data-q="all" data-m="' + m.key + '"' + (hasRole ? ' title="Tick every right this role can hold, for this module only"' : ' disabled title="Select a role first"') + '>Full access</button> ' +
          '<button type="button" class="btn" data-q="none" data-m="' + m.key + '" title="Untick everything in this row">Untick all</button></td></tr>').join("")).join("") + "</tbody></table></div>" +
      '<div class="card-sub" style="margin-top:6px"><span class="acc-key inh"></span> from role &nbsp; <span class="acc-key grant"></span> extra for this user &nbsp; <span class="acc-key deny"></span> removed for this user &nbsp; <span class="acc-key blk"></span> not allowed for this role</div>';
    const applyCb = (cb) => {
      const k = cb.dataset.k, [m, a] = k.split(":"), inh = (base[m] || []).indexOf(a) >= 0;
      if (cb.checked) { if (inh) delete ov[k]; else ov[k] = "GRANT"; } else { if (inh) ov[k] = "DENY"; else delete ov[k]; }
      const td = cb.parentElement; td.className = "c " + (ov[k] === "GRANT" ? "grant" : ov[k] === "DENY" ? "deny" : inh ? "inh" : "");
    };
    host.querySelectorAll("input[data-k]").forEach((cb) => (cb.onchange = () => applyCb(cb)));
    /* Quick set per module row: Operator / Admin / Clear. Cells the role can never hold stay untouched. */
    /* Search: hides rows that don't match (their ticks are kept) and group headings with nothing left. */
    host.querySelector(".acc-mx-search").oninput = (ev) => {
      const q = ev.target.value.trim().toLowerCase(), shown = {};
      host.querySelectorAll("tr[data-row]").forEach((tr) => {
        const ok = !q || tr.dataset.name.indexOf(q) >= 0;
        tr.style.display = ok ? "" : "none";
        if (ok) shown[tr.dataset.row] = true;
      });
      host.querySelectorAll("tr.grp").forEach((tr) => (tr.style.display = shown[tr.dataset.grp] ? "" : "none"));
    };
    /* "Full access" = every box the CHOSEN role can hold (Operator -> Operator's rights, Admin -> Admin's rights);
       boxes the role can never hold are disabled and stay untouched. */
    host.querySelectorAll("button[data-q]").forEach((btn) => (btn.onclick = () => {
      const m = btn.dataset.m, on = btn.dataset.q === "all";
      host.querySelectorAll('input[data-k^="' + m + ':"]').forEach((cb) => {
        if (cb.disabled) return;
        cb.checked = on; applyCb(cb);
      });
    }));
    return { value: () => Object.keys(ov).map((k) => { const [m, a] = k.split(":"); return { module: m, action: a, effect: ov[k] }; }) };
  }

  /* ---------- roles ---------- */
  async function rolesTab(el, body) {
    await ensureMeta();
    S.roles = (await j("/rbac/roles")).roles;
    body.innerHTML = '<div class="card-sub" style="margin-bottom:10px">Roles give the <b>baseline</b>. Individual users can be given more or less on the Users tab, so two people with the same role can have different permissions.' + (isSuper() ? "" : " Only a Super Admin can change roles.") + "</div>" +
      '<div class="acc-wrap"><table class="acc-tbl"><thead><tr><th>Role</th><th>Level</th><th>Users</th><th>Can ever hold</th><th>Baseline grants</th><th></th></tr></thead><tbody>' +
      S.roles.map((r) => "<tr><td><b>" + esc(r.name) + "</b><div class='card-sub'>" + esc(r.description || "") + "</div></td><td>" + r.level + "</td><td>" + r.users + "</td><td>" + (r.ceiling ? esc(r.ceiling.join(", ")) : "everything") + "</td><td>" +
        Object.keys(r.permissions).length + " module(s)</td><td>" + (isSuper() && r.key !== "super_admin" ? '<button class="btn sm" data-r="' + r.key + '">Edit baseline</button>' : "") + "</td></tr>").join("") + "</tbody></table></div>";
    body.querySelectorAll("button[data-r]").forEach((b) => (b.onclick = () => roleDialog(el, b.dataset.r)));
  }
  function roleDialog(el, key) {
    const r = S.roles.find((x) => x.key === key);
    const close = RMS.modal("Baseline permissions - " + r.name, '<div id="rd_mx"></div><div class="acc-actions"><span id="rd_msg" class="card-sub"></span><span style="flex:1"></span><button class="btn ghost" id="rd_c">Cancel</button><button class="btn primary" id="rd_s">Save role</button></div>', { width: 980 });
    const mx = permMatrix($("#rd_mx"), r.permissions, [], r.ceiling, r.level);
    $("#rd_c").onclick = close;
    $("#rd_s").onclick = async () => {
      const perms = {};
      document.querySelectorAll("#rd_mx input[data-k]").forEach((cb) => { if (cb.checked && !cb.disabled) { const [m, a] = cb.dataset.k.split(":"); (perms[m] = perms[m] || []).push(a); } });
      try { await j("/rbac/roles/" + key + "/permissions", { method: "PUT", body: JSON.stringify({ permissions: perms }) }); S.roles = null; close(); render(el); doneBox("Role saved", "Baseline permissions for " + r.name + " were updated and apply immediately to everyone with this role."); }
      catch (e) { const m = $("#rd_msg"); m.textContent = e.message; m.style.color = "var(--err)"; RMS.toast("err", "Could not save", e.message); }
    };
  }

  /* ---------- audit ---------- */
  async function auditTab(el, body) {
    const d = await j("/rbac/audit?page_size=100");
    body.innerHTML = '<div class="card-sub" style="margin-bottom:8px">Append-only. Nobody - including Super Admin - can edit or delete these rows from the application.</div>' +
      '<div class="acc-wrap"><table class="acc-tbl"><thead><tr><th>When</th><th>By</th><th>Event</th><th>Target</th><th>Module / action</th><th>Before → After</th><th>From</th></tr></thead><tbody>' +
      d.rows.map((r) => "<tr><td class='mono'>" + esc(String(r.ts).replace("T", " ")) + "</td><td>" + esc(r.actor || "") + "</td><td><span class='badge " + (/DENIED/.test(r.event) ? "err" : /WOULD/.test(r.event) ? "warn" : "dim") + "'>" + esc(r.event) + "</span></td><td>" + esc(r.target || "") + "</td><td>" + esc((r.module || "") + (r.action ? " / " + r.action : "")) + "</td><td class='mono' style='max-width:280px;overflow:hidden;text-overflow:ellipsis'>" + esc((r.old || "") + (r.old || r.new ? " → " : "") + (r.new || "")) + "</td><td>" + esc(r.ip || "") + "</td></tr>").join("") +
      "</tbody></table></div><div class='card-sub' style='margin-top:6px'>" + d.total + " record(s); showing the latest " + d.rows.length + ".</div>";
  }

  RMS.pages = RMS.pages || {};
  RMS.pages.access = {
    title: "User & Access Management", crumb: "Users, roles, permissions and the audit trail",
    mount(el) { S.mods = null; S.roles = null; shell(el); render(el); },
  };
})();
