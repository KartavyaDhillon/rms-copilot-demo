/* rbac.js - permission runtime for the shell AND the embedded console (dashboard.html).
   SECURITY NOTE: this file only shapes the UI. Every rule is enforced again by the server on every request
   (core/rbac_mw.py); hiding a button here is a courtesy, never the protection.

   RMS.perm.can(module, action)  -> true/false   (true whenever RBAC is not being enforced)
   RMS.perm.any(module)          -> has at least VIEW on the module
   RMS.perm.apply(root)          -> hides/disables elements carrying  data-perm="module:ACTION"
   RMS.perm.deny(msg)            -> the standard "You don't have permission" popup
   Also: wraps fetch/EventSource so a 401/403 from the server becomes a clear message instead of a mystery. */
(function () {
  window.RMS = window.RMS || {};
  const P = (RMS.perm = RMS.perm || {});
  P.me = null; P.enforced = false; P.ready = null;
  let _ended = false, _lastPop = 0;

  const origFetch = window.fetch.bind(window);

  P.can = function (module, action) {
    if (!P.enforced || !P.me) return true;
    if (P.me.is_super) return true;
    const a = (P.me.permissions || {})[module];
    return !!(a && a.indexOf((action || "VIEW").toUpperCase()) >= 0);
  };
  P.any = function (module) { return P.can(module, "VIEW"); };
  P.anyOf = function (modules) { return !P.enforced || (modules || []).some((m) => P.any(m)); };

  function popup(title, text, kind) {
    try {
      if (window.RMS && RMS.modal && document.getElementById("modalRoot")) {
        RMS.modal(title, '<div style="padding:6px 2px;font-size:13.5px;line-height:1.55">' + RMS.esc(text) + "</div>",
          { width: 440, icon: kind === "err" ? "alert" : "info" });
        return;
      }
    } catch (e) { /* fall through */ }
    // embedded console (no RMS.modal): small in-page panel, never a browser alert()
    let el = document.getElementById("rbacDeny");
    if (!el) {
      el = document.createElement("div");
      el.id = "rbacDeny";
      el.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:2147483000;display:flex;align-items:center;justify-content:center";
      el.innerHTML = '<div style="background:#111827;color:#e5e7eb;border:1px solid #374151;border-radius:12px;max-width:440px;width:92vw;padding:20px 22px;font:14px/1.5 system-ui,sans-serif">' +
        '<div style="font-weight:700;font-size:15px;margin-bottom:8px" id="rbacDenyT"></div><div id="rbacDenyM"></div>' +
        '<div style="text-align:right;margin-top:16px"><button id="rbacDenyX" style="background:#2563eb;color:#fff;border:0;border-radius:8px;padding:7px 16px;font-weight:600;cursor:pointer">OK</button></div></div>';
      document.body.appendChild(el);
      el.querySelector("#rbacDenyX").onclick = () => el.remove();
    }
    el.querySelector("#rbacDenyT").textContent = title;
    el.querySelector("#rbacDenyM").textContent = text;
  }

  P.deny = function (msg) {
    const now = Date.now();
    if (now - _lastPop < 2500) return;      // one popup at a time
    _lastPop = now;
    popup("No permission", msg || "You don't have permission to access this feature. Ask an administrator if you need it.", "warn");
  };

  P.sessionEnded = function (code) {
    if (_ended) return;
    _ended = true;
    const msg = code === "account_disabled"
      ? "Your account has been disabled. Contact the RMS tech desk."
      : "Your session has ended. Please sign in again.";
    popup(code === "account_disabled" ? "Account disabled" : "Signed out", msg, "err");
    setTimeout(() => { location.href = "/login"; }, 2600);
  };

  function handleDenied(status, body) {
    const code = body && body.code;
    if (status === 401 && (code === "unauthenticated" || code === "account_disabled")) return P.sessionEnded(code);
    if (status === 403 && code === "forbidden") {
      // background polls for things you may not VIEW stay silent; an attempted action explains itself
      if (body.action && body.action !== "VIEW") P.deny(body.error);
    }
  }

  /* every fetch in the page: look at 401/403 JSON from the RBAC layer */
  window.fetch = function (input, init) {
    return origFetch(input, init).then((r) => {
      if (r.status === 401 || r.status === 403) {
        try { r.clone().json().then((b) => handleDenied(r.status, b)).catch(() => {}); } catch (e) { /* ignore */ }
      }
      return r;
    });
  };

  /* streaming endpoints (EventSource) cannot show a JSON error: on an immediate failure, ask /rbac/check */
  if (window.EventSource && !window.EventSource.__rbacWrapped) {
    const OrigES = window.EventSource;
    const W = function (url, cfg) {
      const es = new OrigES(url, cfg);
      let opened = false;
      es.addEventListener("open", () => { opened = true; });
      es.addEventListener("error", () => {
        if (opened || es.readyState !== 2) return;
        origFetch("/rbac/check?method=GET&path=" + encodeURIComponent(String(url)), { credentials: "same-origin" })
          .then((r) => r.json()).then((j) => {
            if (j && j.allowed === false) P.deny("You don't have permission to " + String(j.action || "use").toLowerCase() + " " + (j.module_name || "this feature") + ".");
          }).catch(() => {});
      });
      return es;
    };
    W.prototype = OrigES.prototype; W.CONNECTING = 0; W.OPEN = 1; W.CLOSED = 2; W.__rbacWrapped = true;
    window.EventSource = W;
  }

  /* pipeline key (as used by the Process Center / ?pipe=) -> permission module. Mirror of
     core/rbac_registry.py PIPE_MODULE (the server's copy is the one that is enforced). */
  P.PIPE = {
    ctcl: "ctcl_vs_nmass", cli: "cli_prudential", r1r2: "r1_r2", reco: "reconciliation", mtfic: "mtf_impact_cost",
    alloc: "allocation_report", ms15: "margin_shortage", probable: "probable", physdel: "physical_delivery",
    physdelfile: "physical_delivery", liveallocation: "live_allocation", mcxcash: "mcx_cash", mcxcomm: "mcx_comm_limit",
    ncdexcomm: "ncdex_comm_limit", ncomm: "ncomm_limit", pld: "pl_derivative", mtfconc: "mtf_concentration", mtfof: "mtf_order_file", cncf11: "cnc_f11",
    payoutchk: "payout_check", obligation: "obligation", tpp: "tpp", mst: "margin_shortfall_track",
    entrisk: "enterprise_risk", captchabal: "captcha_balance", files70: "files_76", dc_master: "daycards",
    dc_sa: "daycards", dc_eodsar: "daycards",
  };
  P.canPipe = function (pipe, action) { const m = P.PIPE[pipe]; return m ? P.can(m, action) : true; };

  /* elements:  data-perm="common_files:DOWNLOAD"  (hide)   data-perm-mode="disable"  (grey out instead) */
  P.apply = function (root) {
    (root || document).querySelectorAll("[data-perm]").forEach((el) => {
      const [m, a] = el.getAttribute("data-perm").split(":");
      const ok = P.can(m, a || "VIEW");
      if (el.getAttribute("data-perm-mode") === "disable") {
        el.disabled = !ok; el.classList.toggle("perm-off", !ok);
        if (!ok) el.title = "You don't have permission for this action";
      } else {
        el.hidden = !ok;
      }
    });
  };

  /* shell navigation: route -> modules (any VIEW unlocks it) */
  const NAV = {
    dashboard: ["ops_dashboard"], history: ["ops_dashboard"], analytics: ["ops_dashboard"], reports: ["ops_dashboard"],
    downloads: ["ops_dashboard", "common_files"], files: ["ops_dashboard", "common_files"], email: ["ops_dashboard"],
    tracker: ["work_tracker"], assistant: ["ai_assistant"], scheduler: ["scheduler"],
    process: null,      // any process module (computed below)
    access: ["users", "roles", "audit"],
    settings: null,     // local appearance only: always available
  };
  P.routeAllowed = function (route) {
    if (route === "access") return !!(P.me && (P.me.is_super || P.anyOf2(["users", "roles", "audit"])));
    if (!P.enforced) return true;
    if (route === "settings") return true;
    if (route === "process") return Object.keys(P.me.permissions || {}).some((m) => (P.me.permissions[m] || []).indexOf("VIEW") >= 0 && !["users", "roles", "audit", "system_settings"].includes(m)) || !!P.me.is_super;
    const need = NAV[route];
    return !need || P.anyOf(need);
  };
  P.firstAllowedRoute = function () {
    const order = ["dashboard", "process", "tracker", "assistant", "scheduler", "access", "settings"];
    return order.find((r) => P.routeAllowed(r)) || "settings";
  };
  P.applyNav = function () {
    document.querySelectorAll(".nav-item[data-route]").forEach((a) => { a.hidden = !P.routeAllowed(a.dataset.route); });
    document.querySelectorAll(".nav-sec").forEach((s) => {           // hide a section title whose items are all hidden
      let n = s.nextElementSibling, any = false;
      while (n && !n.classList.contains("nav-sec")) { if (n.matches(".nav-item") && !n.hidden) any = true; n = n.nextElementSibling; }
      s.hidden = !any;
    });
  };

  P.load = function () {
    P.ready = origFetch("/rbac/me", { credentials: "same-origin", cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((me) => {
        if (me && me.ok) {
          P.me = me; P.enforced = me.mode === "enforce";
          RMS.me = me;
        } else { P.me = null; P.enforced = false; }
        // "access" (User & Access) is shown to anyone who may view users/roles/audit, even when RBAC is not enforced
        const acc = document.querySelector('.nav-item[data-route="access"]');
        if (acc && P.me) acc.hidden = !(P.me.is_super || P.anyOf2(["users", "roles", "audit"]));
        if (P.enforced) P.applyNav();
        P.apply(document);
        document.dispatchEvent(new CustomEvent("rms:perm", { detail: P.me }));
        return P.me;
      })
      .catch(() => null);
    return P.ready;
  };
  P.anyOf2 = function (modules) {
    const pm = (P.me && P.me.permissions) || {};
    return modules.some((m) => (pm[m] || []).indexOf("VIEW") >= 0);
  };

  /* periodic refresh: a revoked permission reaches an open screen within a minute even with no clicks */
  setInterval(() => { if (!document.hidden && P.me) P.load(); }, 60000);
  document.addEventListener("DOMContentLoaded", P.load);
  if (document.readyState !== "loading") P.load();
})();
