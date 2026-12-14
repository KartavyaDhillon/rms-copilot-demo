    const ftpLine = (f) => {
      if (!f || f.configured === undefined) return "";
      if (!f.configured) return "Automatic fetch from the FTP is not set up yet. Uploading by hand works as always.";
      const fl = f.files || {};
      const live = Object.keys(fl).filter((n) => (fl[n] || {}).status === "downloading").map((n) => {
        const x = fl[n];
        const bar = x.pct != null ? '<div style="height:8px;margin:4px 0 6px;border-radius:5px;background:rgba(127,127,127,.25);overflow:hidden"><div style="height:100%;width:' + x.pct + '%;background:#4f9dff;transition:width .8s"></div></div>' : "";
        return esc(n) + ": " + esc(x.detail || "") + bar; }).join("");
      const bad = Object.keys(fl).filter((n) => ["error", "not on ftp", "being written"].includes((fl[n] || {}).status)).map((n) => '<span style="color:var(--err)">' + esc(n) + ": " + esc(fl[n].detail || "") + "</span>").join("<br>");
      return live || bad;
    };
/* pages/process.js — Process Center.
   The battle-tested execution console (dashboard.html) embedded UNCHANGED via
   /legacy?embed=1 (same origin, so SSE, captcha/token popups, everything works
   exactly as before). The iframe is created once and never destroyed: leaving
   the page only hides it, so live runs, log streams and pollers keep going
   while you check the Dashboard or History.

   Embedded mode is a CLEAN PRODUCTION EXECUTION SCREEN: the console's inner
   sidebar AND its internal views (Console/Downloads/Compliance/Agents/Data
   Explorer/Audit Log/Reports/Workflows) are not exposed here at all — no tabs,
   no toolbar, no relocated navigation (per explicit request). The page shows
   the four production workflows and nothing else. Every internal/developer
   view remains available on the standalone /legacy page, unchanged. */
(function () {
  window.RMS = window.RMS || {};
  const $ = RMS.$;
  let booted = false;

  /* Jump from the dashboard (a failed row): open the Process Center, scroll to that process's box / card tile and mark it.
     A KPI card tile (OBLIGATION REPORT, CNC F11 ...) is opened too. item = {pipe, pipe_name}. */
  function pcFindBox(d, item) {
    const norm = (t) => String(t || "").toUpperCase().replace(/[^A-Z0-9]+/g, " ").trim();
    const pipe = String(item.pipe || "");
    let el = pipe && pipe !== "sched" ? d.getElementById(pipe === "sa" ? "saBox" : "pxBox-" + pipe) : null;
    if (el) return { el, tile: false };
    const want = norm(item.pipe_name);
    if (!want) return null;
    const tiles = [].slice.call(d.querySelectorAll(".tile"));
    const nm = (t) => { const n = t.querySelector(".tile-name"); return n ? norm(n.textContent) : ""; };
    el = tiles.filter((t) => nm(t).indexOf(want) === 0)[0] || tiles.filter((t) => nm(t).indexOf(want) >= 0)[0];
    if (el) return { el, tile: true };
    const boxes = [].slice.call(d.querySelectorAll(".sa-box"));
    el = boxes.filter((b) => { const h = b.querySelector("h1,h2,h3,.sa-title,.sa-head,b"); return h && norm(h.textContent).indexOf(want) >= 0; })[0];
    return el ? { el, tile: false } : null;
  }
  RMS.focusProcess = function (item, onMiss) {
    RMS.go("process");
    let n = 0;
    const iv = setInterval(() => {
      if (++n > 40) { clearInterval(iv); if (onMiss) onMiss(); return; }
      let d = null;
      try { const fr = $("#pcFrame"); d = fr && fr.contentDocument; } catch (e) { d = null; }
      if (!d || d.readyState !== "complete") return;
      const hit = pcFindBox(d, item || {});
      if (!hit) { if (n > 10) { clearInterval(iv); if (onMiss) onMiss(); } return; }
      clearInterval(iv);
      const el = hit.el;
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      const old = el.style.boxShadow;
      el.style.transition = "box-shadow .4s";
      el.style.boxShadow = "0 0 0 3px #f87171";
      setTimeout(() => { el.style.boxShadow = old; }, 4000);
      if (hit.tile) { const b = el.querySelector(".tbtn"); if (b) setTimeout(() => b.click(), 500); }
    }, 300);
  };

  RMS.pages = RMS.pages || {};
  RMS.pages.process = {
    title: "Process Center", crumb: "Execute and monitor today's automation workflows.",
    keepAlive: true,
    mount(el) {
      if (booted) return;
      // NOTE: no page title inside the content area — the platform topbar above
      // already says "Process Center"; this slim bar only carries utilities.
      el.innerHTML =
        '<div class="pc-bar"><div class="l"><span id="pcFilt" style="display:none;gap:8px;align-items:center;font-size:12.5px"></span></div>' +
        '<div style="display:flex;gap:8px">' +
        '<button class="btn sm ghost pc-tcs" id="pcTcs" data-state="unknown" title="Who is using the TCS BANCS (MCX eclear) login right now, and who is next. Click for details."><span class="dot"></span><span class="lbl">TCS BANCS</span><b id="pcTcsState">\u2026</b></button>' +
        '<button class="btn sm ghost" id="pcAuto" title="Automatic captcha and RSA-token filling, and the low-balance e-mail">\u26a1 AUTOFILL</button>' +
        '<button class="btn sm primary" id="pcCommon" style="font-weight:700" title="Upload today\'s HOLDING and RISK_REPORT files">' + RMS.icon("download") + " Upload Common Files</button>" +
        '<button class="btn sm ghost" id="pcContacts" title="Employee leaving? Replace or delete a phone number / e-mail everywhere it is used. Password protected.">\ud83d\udcc7 Change email / number</button></div></div>' +
        '<iframe class="pc-frame" id="pcFrame" src="/legacy?embed=1"></iframe>';
      RMS.mountIcons(el);
      $("#pcContacts").onclick = contactsOpen;
      $("#pcCommon").onclick = openCommon;
      $("#pcFrame").addEventListener("load", () => { if (RMS.pcApply) RMS.pcApply(""); });   // a reloaded console shows everything again
      captchaAutoInit();
      tcsInit();
      booted = true;
    },
  };

  /* ── TCS BANCS status chip: free / in use (who, how long) / clash, plus who is next. Read-only: /ops/tcs-status ── */
  let tcsLast = null, tcsTimer = null, tcsTick = null;
  const tcsStart = {};            // holder name -> start time (ms) worked out from elapsed_s, so the chip counts every second
  function tcsLive(h) {
    if (!h || h.elapsed_s == null) return null;
    const st = tcsStart[h.name];
    return st ? Math.max(0, Math.floor((Date.now() - st) / 1000)) : h.elapsed_s;
  }
  function tcsNoteStarts(d) {
    const now = Date.now(), seen = {};
    ((d && d.holders) || []).forEach((h) => {
      if (h.elapsed_s == null) return;
      seen[h.name] = 1;
      const st = now - h.elapsed_s * 1000, old = tcsStart[h.name];
      // keep the earlier start when it is the same run (the server answer can be ~2 s old) - the clock never steps back
      tcsStart[h.name] = old && Math.abs(old - st) < 10000 ? Math.min(old, st) : st;
    });
    Object.keys(tcsStart).forEach((k) => { if (!seen[k]) delete tcsStart[k]; });
  }
  const tcsMin = (s) => (s == null ? "" : Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"));
  function tcsWhenText(n) {
    if (!n) return "nothing scheduled today";
    return n.name + " at " + n.at + (n.minutes > 0 ? " (in " + (n.minutes >= 60 ? Math.floor(n.minutes / 60) + " h " + (n.minutes % 60) + " min" : n.minutes + " min") + ")" : " (now)");
  }
  function tcsPaint() {
    const el = $("#pcTcsState"); if (!el) return;
    const d = tcsLast;
    const chip = $("#pcTcs"); if (chip) chip.dataset.state = d && d.state ? d.state : "unknown";
    if (!d || d.state === "unknown") { el.innerHTML = '<span style="color:#9ca3af">unknown</span>'; return; }
    if (d.state === "free") {
      el.innerHTML = "<span>free</span>";
    } else if (d.state === "busy") {
      const h = d.holders[0];
      el.innerHTML = "<span title=\"" + esc(h.name) + "\">in use: " + esc(h.short || h.name) + (h.elapsed_s != null ? " \u00b7 " + tcsMin(tcsLive(h)) : "") + "</span>";
    } else {
      el.innerHTML = "<span>" + d.holders.length + " at once \u2014 clash</span>";
    }
  }
  async function tcsRefresh() {
    if (document.hidden) return;
    try { tcsLast = await (await fetch("/ops/tcs-status", { credentials: "same-origin" })).json(); } catch (e) { return; }
    tcsNoteStarts(tcsLast);
    tcsPaint();
  }
  /* ── How the two MCX files (MCX Deposit + MCX 90%) are downloaded: ONE switch for every process that logs in to TCS BANCS.
        grid = rows straight from the search grid (fast) | queue = the previous method (queue an export, wait, download).
        Server side: /ops/mcx-download-mode (core/mcx_grid.py). Takes effect on the next download. ── */
  function mcxModeBtn(mode, txt, cur) {
    return '<button class="btn sm ' + (cur === mode ? "primary" : "ghost") + '" data-mcxmode="' + mode + '" style="justify-content:center">' + txt + "</button>";
  }
  function mcxModeHtml(dm) {
    if (!dm || !dm.mode) return "";
    return '<div id="mcxModeBox" style="border:1px solid rgba(128,128,128,.3);border-radius:10px;padding:10px 12px;margin-bottom:12px">' +
      '<div style="margin-bottom:6px"><b>How the MCX Deposit + MCX 90% files are downloaded</b></div>' +
      '<div style="display:flex;gap:8px;margin-bottom:6px">' + mcxModeBtn("grid", "Grid view (fast)", dm.mode) + mcxModeBtn("queue", "Queue + export (previous)", dm.mode) + "</div>" +
      '<div style="opacity:.75;font-size:12px">Now: <b id="mcxModeNow">' + esc(dm.label || dm.mode) + "</b>" + (dm.env_override ? " · fixed by the MCX_DOWNLOAD_MODE setting on the server" : "") +
      '<br>Grid view reads the rows straight from the portal grid (about a minute, no export queue; 5 tries, a new login with the next RSA code if the session ends). Queue + export is the previous way: it queues an export on the portal and waits for it. ' +
      "One choice for every process that downloads these files (Short Allocation, CLI, CTCL, Margin Shortage, Live Allocation, MCX Cash, PROBABLE). It applies from the next download.</div></div>";
  }
  function mcxModePaint(dm) {
    document.querySelectorAll("[data-mcxmode]").forEach((b) => { b.className = "btn sm " + (b.dataset.mcxmode === dm.mode ? "primary" : "ghost"); });
    const n = document.getElementById("mcxModeNow"); if (n) n.textContent = dm.label || dm.mode;
  }
  document.addEventListener("click", async (ev) => {
    const b = ev.target && ev.target.closest ? ev.target.closest("[data-mcxmode]") : null;
    if (!b) return;
    try {
      const r = await (await fetch("/ops/mcx-download-mode", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ mode: b.dataset.mcxmode }) })).json();
      if (r && r.ok) { if (tcsLast) tcsLast.download_mode = r; mcxModePaint(r); }
      else popup("MCX download method", (r && r.error) || "Could not change it", false);
    } catch (e) { popup("MCX download method", "Could not reach the server: " + e.message, false); }
  });

  /* ── eclear ID switch: which of TWO IDs every process uses for TCS BANCS (MCX eclear). Server side: /ops/eclear-id (core/eclear_active.py).
        Popup 1 (this TCS BANCS window) only SHOWS the ID in use (locked). "Change ID..." asks for the Change-ID password (its own password, set
        here the first time - NOT the Credentials password), like the Credentials buttons do, then opens the Change popup (two ID cards, Switch). Each card has its own Edit and Token path popup.
        The password is kept in memory for 10 minutes only and is sent with every action (the server checks it each time).
        It applies from the next login. ── */
  let eclLast = null, eclPw = "", eclPwAt = 0;
  const ECL_PW_MS = 10 * 60 * 1000;
  const eclBox = "border:1px solid rgba(128,128,128,.3);border-radius:10px;padding:10px 12px;margin-bottom:12px";
  const eclInp = (mb) => 'style="display:block;box-sizing:border-box;width:100%;padding:8px 10px;border-radius:8px;border:1px solid rgba(128,128,128,.4);background:transparent;color:inherit;margin:0 0 ' + (mb == null ? 0 : mb) + 'px"';
  const eclPwOk = () => !!eclPw && Date.now() - eclPwAt < ECL_PW_MS;
  async function eclRefresh() {
    try { eclLast = await (await fetch("/ops/eclear-id", { credentials: "same-origin" })).json(); } catch (e) { /* older server: row stays hidden */ }
  }
  async function eclPost(path, body) {
    try {
      return await (await fetch("/ops/eclear-id/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) })).json();
    } catch (e) { return { ok: false, error: "Could not reach the server: " + e.message }; }
  }
  const eclMsg = (t, ok) => { const m = document.getElementById("eclMsg"); if (m) { m.style.color = ok ? "#4ade80" : "#f87171"; m.textContent = t; } };
  const eclLine = (a, b) => '<div style="display:flex;justify-content:space-between;gap:8px;font-size:12px;padding:4px 0;border-top:1px solid rgba(128,128,128,.2)"><span style="opacity:.65">' + a + "</span><span>" + b + "</span></div>";
  function eclLastText(d) {
    const l = d && d.last;
    return l && l.at ? "Last switch: " + esc(String(l.at).replace("T", " ")) + (l.by ? " by " + esc(l.by) : "") + " (ID " + l.from + " to ID " + l.to + ")" : "";
  }
  function eclRowHtml(d) {
    if (!d || !d.ok || !d.slots) return "";
    const a = d.slots[String(d.active)];
    return '<div id="eclRowBox" style="' + eclBox + '"><div style="display:flex;justify-content:space-between;gap:10px;align-items:flex-start"><div>' +
      '<div style="margin-bottom:4px"><b>eclear ID in use</b> <span style="font-size:11px;padding:1px 8px;border-radius:999px;border:1px solid #9ca3af;color:#9ca3af">locked</span></div>' +
      '<div style="font-size:12px"><b>ID ' + a.slot + "</b>: " + esc(a.user || "not set") + "</div>" +
      '<div style="font-size:12px;opacity:.75">All processes and the Scheduler use it. RSA token: ' + (a.token_found ? "found" : '<span style="color:#f87171">not found</span>') + "." +
      (eclLastText(d) ? "<br>" + eclLastText(d) : "") + "</div></div>" +
      '<button class="btn sm ghost" data-ecl="ask" style="white-space:nowrap">Change ID...</button></div></div>';
  }
  /* popup: the password (same idea as the Credentials buttons) */
  function eclAsk() {
    const create = eclLast && eclLast.ok && !eclLast.unlock_set;
    RMS.modal("Authorise", create
      ? '<div style="font-size:13px;line-height:1.6;margin-bottom:12px">Changing the <b>eclear ID</b> is protected.<br>Create a password for it now. You will enter it every time you press Change ID.</div>' +
        '<div style="margin-bottom:6px;font-size:12px;opacity:.75">New password (at least 4 characters)</div><input id="eclNewPw" type="password" autocomplete="new-password" placeholder="new password" ' + eclInp(12) + '>' +
        '<div style="margin-bottom:6px;font-size:12px;opacity:.75">Type it again</div><input id="eclNewPw2" type="password" autocomplete="new-password" placeholder="repeat password" ' + eclInp(12) + '>' +
        '<button class="btn sm primary" data-ecl="create" style="width:100%;justify-content:center">Create &amp; continue</button><div id="eclMsg" style="font-size:12px;min-height:16px;margin-top:8px"></div>'
      : '<div style="font-size:13px;line-height:1.6;margin-bottom:12px">Changing the <b>eclear ID</b> is protected.<br>Enter your Change-ID password to continue.</div>' +
        '<div style="margin-bottom:6px;font-size:12px;opacity:.75">Password</div><input id="eclAskPw" type="password" autocomplete="off" placeholder="enter password" ' + eclInp(12) + '>' +
        '<button class="btn sm primary" data-ecl="verify" style="width:100%;justify-content:center">Verify &amp; continue</button><div id="eclMsg" style="font-size:12px;min-height:16px;margin-top:8px"></div>',
      { width: 420, icon: "plug" });
    setTimeout(() => { const i = document.getElementById(create ? "eclNewPw" : "eclAskPw"); if (i) i.focus(); }, 60);
  }
  /* popup: change the Change-ID password */
  function eclOpenPw() {
    RMS.modal("Change the password",
      '<div style="font-size:13px;line-height:1.6"><div style="margin-bottom:10px"><button class="btn sm ghost" data-ecl="change">Back</button></div>' +
      '<div style="margin-bottom:4px;font-size:12px;opacity:.75">Current password</div><input id="eclCurPw" type="password" autocomplete="off" ' + eclInp(12) + '>' +
      '<div style="margin-bottom:4px;font-size:12px;opacity:.75">New password (at least 4 characters)</div><input id="eclNewPw" type="password" autocomplete="new-password" ' + eclInp(12) + '>' +
      '<div style="margin-bottom:4px;font-size:12px;opacity:.75">Type the new one again</div><input id="eclNewPw2" type="password" autocomplete="new-password" ' + eclInp(16) + '>' +
      '<div style="display:flex;justify-content:flex-end"><button class="btn sm primary" data-ecl="savepw">Save</button></div><div id="eclMsg" style="font-size:12px;min-height:16px;margin-top:8px"></div></div>', { width: 420, icon: "plug" });
  }
  /* popup: the Change popup - two ID cards */
  function eclCardHtml(s, d) {
    const act = s.active;
    return '<div style="flex:1;min-width:230px;border:' + (act ? "2px solid #60a5fa" : "1px solid rgba(128,128,128,.35)") + ';border-radius:12px;padding:12px 14px">' +
      '<div style="font-size:15px;margin-bottom:2px"><b>ID ' + s.slot + "</b>" + (act ? ' <span style="font-size:11px;padding:1px 8px;border-radius:999px;background:rgba(96,165,250,.2);color:#60a5fa">in use</span>' : "") + "</div>" +
      '<div style="font-size:12px;opacity:.75;margin-bottom:8px">' + esc(s.user || "not set") + "</div>" +
      eclLine("Password", s.password_set ? '<span style="color:#4ade80">set</span>' : '<span style="color:#f87171">not set</span>') +
      eclLine("RSA token", s.token_found ? '<span style="color:#4ade80">found</span>' : s.token_set ? '<span style="color:#f87171">file not found</span>' : '<span style="color:#f87171">not set</span>') +
      eclLine("Used by", act ? d.used_by.length + " processes + Scheduler" : "nobody") +
      '<div style="margin-top:10px;display:flex;gap:8px"><button class="btn sm ghost" data-ecl="editslot" data-slot="' + s.slot + '">Edit user / password</button>' +
      '<button class="btn sm ghost" data-ecl="tokpath" data-slot="' + s.slot + '">Token path</button></div></div>';
  }
  function eclOpenChange(msg, ok) {
    const d = eclLast; if (!d || !d.ok) return;
    const other = d.active === 1 ? 2 : 1, o = d.slots[String(other)];
    const busy = d.tcs_state === "busy" || d.tcs_state === "clash";
    RMS.modal("Change eclear ID",
      '<div style="font-size:13px;line-height:1.6"><div style="margin-bottom:10px"><button class="btn sm ghost" data-ecl="back">Back</button></div>' +
      '<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px">' + eclCardHtml(d.slots["1"], d) + eclCardHtml(d.slots["2"], d) + "</div>" +
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap"><div style="font-size:12px;opacity:.75;flex:1;min-width:200px">Applies from the next login. A run in progress keeps its ID.</div>' +
      '<button class="btn sm primary" data-ecl="switch" data-slot="' + other + '">Switch all to ID ' + other + "</button></div>" +
      (busy ? '<div style="font-size:12px;color:#f87171;margin-top:8px">A process is logged in to TCS BANCS right now. Switching is blocked until it is Free.</div>' : "") +
      (!o.ready ? '<div style="font-size:12px;color:#fbbf24;margin-top:8px">' + esc(o.why_not) + "</div>" : "") +
      '<div style="margin-top:10px"><button class="btn sm ghost" data-ecl="pw">Change password</button></div>' +
      '<div id="eclMsg" style="font-size:12px;min-height:16px;margin-top:8px"></div></div>', { width: 600, icon: "plug" });
    if (msg) eclMsg(msg, ok !== false);
  }
  /* popup: one ID - user and password */
  function eclOpenEdit(n) {
    const s = eclLast && eclLast.slots ? eclLast.slots[String(n)] : null; if (!s) return;
    RMS.modal("ID " + n + ": user and password",
      '<div style="font-size:13px;line-height:1.6"><div style="margin-bottom:10px"><button class="btn sm ghost" data-ecl="change">Back</button></div>' +
      '<div style="margin-bottom:4px;font-size:12px;opacity:.75">User ID</div><input id="eclEditUser" value="' + esc(s.user || "") + '" autocomplete="off" ' + eclInp(12) + '>' +
      '<div style="margin-bottom:4px;font-size:12px;opacity:.75">New password <span>(' + (s.password_set ? "one is set now" : "none set") + ')</span></div>' +
      '<input id="eclEditPass" type="password" autocomplete="new-password" placeholder="leave blank to keep current" ' + eclInp(16) + '>' +
      '<div style="display:flex;gap:8px;justify-content:flex-end"><button class="btn sm primary" data-ecl="saveslot" data-slot="' + n + '">Save</button></div>' +
      '<div id="eclMsg" style="font-size:12px;min-height:16px;margin-top:8px"></div></div>', { width: 440, icon: "plug" });
  }
  /* popup: one ID - RSA token path */
  function eclOpenTok(n) {
    const s = eclLast && eclLast.slots ? eclLast.slots[String(n)] : null; if (!s) return;
    const f = (key, label, hint) => '<div style="margin-bottom:4px;font-size:12px;opacity:.75">' + label + (hint ? " (now " + esc(hint) + ")" : " (not set)") + "</div>" +
      '<input data-ecltok="' + key + '" autocomplete="off" placeholder="full path on this PC, blank keeps current" ' + eclInp(12) + '>';
    RMS.modal("ID " + n + ": RSA token path",
      '<div style="font-size:13px;line-height:1.6"><div style="margin-bottom:10px"><button class="btn sm ghost" data-ecl="change">Back</button></div>' +
      '<div style="font-size:12px;opacity:.75;margin-bottom:10px">Path of the token file on the PC that runs the console. The .sdtid file is used first, the zip only if there is no .sdtid.</div>' +
      f("sdtid", ".sdtid file", s.sdtid_hint) + f("zip", "or token zip", s.zip_hint) +
      '<div style="display:flex;gap:8px;justify-content:flex-end"><button class="btn sm primary" data-ecl="savetok" data-slot="' + n + '">Save</button></div>' +
      '<div id="eclMsg" style="font-size:12px;min-height:16px;margin-top:8px"></div></div>', { width: 520, icon: "plug" });
  }
  async function eclVerify() {
    const i = document.getElementById("eclAskPw"), pw = i ? i.value : "";
    eclMsg("Checking...", true);
    const r = await eclPost("verify", { code: pw });
    if (!r || !r.ok) { eclMsg((r && r.error) || "Wrong password.", false); return; }
    eclPw = pw; eclPwAt = Date.now();
    await eclRefresh(); eclOpenChange();
  }
  async function eclCreate() {
    const p1 = (document.getElementById("eclNewPw") || {}).value || "", p2 = (document.getElementById("eclNewPw2") || {}).value || "";
    if (p1 !== p2) { eclMsg("The two passwords are not the same.", false); return; }
    const r = await eclPost("unlock-code", { new_code: p1 });
    if (!r || !r.ok) { eclMsg((r && r.error) || "Could not set it.", false); return; }
    eclLast = r; eclPw = p1; eclPwAt = Date.now(); eclOpenChange("Password created.", true);
  }
  document.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && ev.target && ev.target.id === "eclAskPw") eclVerify();
    if (ev.key === "Enter" && ev.target && ev.target.id === "eclNewPw2") eclCreate(); });
  document.addEventListener("click", async (ev) => {
    const b = ev.target && ev.target.closest ? ev.target.closest("[data-ecl]") : null;
    if (!b) return;
    const act = b.dataset.ecl, n = Number(b.dataset.slot || 0), val = (id) => { const e = document.getElementById(id); return e ? e.value : ""; };
    if (act === "ask") { await eclRefresh(); eclAsk(); return; }
    if (act === "create") { await eclCreate(); return; }
    if (act === "verify") { await eclVerify(); return; }
    if (act === "back") { eclPw = ""; await tcsRefresh(); await eclRefresh(); RMS.modal("TCS BANCS login (MCX eclear)", tcsDetailHtml(), { width: 520, icon: "plug" }); return; }
    if (!eclPwOk()) { eclPw = ""; eclAsk(); return; }                  // asked more than 10 minutes ago: ask again
    if (act === "change") { await eclRefresh(); eclOpenChange(); return; }
    if (act === "editslot") { eclOpenEdit(n); return; }
    if (act === "pw") { eclOpenPw(); return; }
    if (act === "savepw") {
      const p1 = val("eclNewPw"), p2 = val("eclNewPw2");
      if (p1 !== p2) { eclMsg("The two new passwords are not the same.", false); return; }
      const r = await eclPost("unlock-code", { new_code: p1, current_code: val("eclCurPw") });
      if (r && r.ok) { eclLast = r; eclPw = p1; eclPwAt = Date.now(); eclOpenChange("Password changed.", true); } else eclMsg((r && r.error) || "Could not change it", false);
      return;
    }
    if (act === "tokpath") { eclOpenTok(n); return; }
    if (act === "switch") {
      eclMsg("Switching...", true);
      const r = await eclPost("switch", { slot: n, code: eclPw });
      if (r && r.ok) { eclLast = r; eclOpenChange("Done. Every process uses ID " + r.active + " from its next login.", true); } else eclMsg((r && r.error) || "Could not switch", false);
      return;
    }
    if (act === "saveslot") {
      const r = await eclPost("slot", { slot: n, code: eclPw, user: val("eclEditUser"), password: val("eclEditPass") });
      if (r && r.ok) { eclLast = r; eclOpenChange("ID " + n + " saved.", true); } else eclMsg((r && r.error) || "Could not save", false);
      return;
    }
    if (act === "savetok") {
      const paths = {}; paths[String(n)] = {};
      document.querySelectorAll("[data-ecltok]").forEach((i) => { if (i.value.trim() !== "") paths[String(n)][i.dataset.ecltok] = i.value.trim(); });
      const r = await eclPost("tokens", { code: eclPw, paths });
      if (r && r.ok) { eclLast = r; eclOpenChange("ID " + n + " token path saved.", true); } else eclMsg((r && r.error) || "Could not save", false);
    }
  });

  /* ── MAIL SENDER switch: who every console e-mail (sent as Kartavya) comes from. Server side: /ops/mail-identity (core/mail_identity.py).
        auto = Kartavya + a note until 1 Dec 2026, then noreply | kartavya = always Kartavya + note | noreply = always noreply.
        Takes effect on the next mail. ── */
  let mailLast = null;
  function mailIdPaint() {
    const s = document.getElementById("pcMailState"); if (!s || !mailLast) return;
    s.textContent = mailLast.effective === "noreply" ? "noreply" : "Kartavya";
    s.style.color = mailLast.effective === "noreply" ? "#4ade80" : "#fbbf24";
  }
  function mailIdHtml(d) {
    const b = (m, t) => '<button class="btn sm ' + (d.mode === m ? "primary" : "ghost") + '" data-mailid="' + m + '" style="justify-content:center">' + t + "</button>";
    const who = (d.old_users && d.old_users.length ? d.old_users : [d.old_user]);
    return '<div style="font-size:13px;line-height:1.6"><div style="margin-bottom:4px">Applies to mails sent as:</div>' +
      '<div style="margin-bottom:8px">' + who.map((u) => "<b>" + esc(u) + "</b>").join("<br>") + '</div>' +
      '<div style="margin-bottom:8px">They go out from: <b>' + esc(d.effective === "noreply" ? d.noreply_user : "their own address (with the note)") + "</b></div>" +
      '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">' + b("auto", "Automatic") + b("kartavya", "Kartavya/Sandeep + note") + b("noreply", "noreply") + "</div>" +
      '<div style="opacity:.75;font-size:12px"><b>Automatic</b>: their own address with the "moving to noreply" note until ' + esc(d.switch_date) + ", then noreply by itself.<br>" +
      "<b>Kartavya/Sandeep + note</b>: always their own address, note above the signature.<br><b>noreply</b>: every mail sent as the addresses above goes out as " + esc(d.noreply_user) + " (replies still go to the person it was sent as).<br>" +
      "Not changed: other people's mails and the Darwinbox mailer (it stays Sandeep). It applies from the next mail.</div>" +
      '<div style="border-top:1px solid rgba(128,128,128,.3);margin-top:12px;padding-top:10px">' +
      '<div style="margin-bottom:4px"><b>noreply password</b> <span id="mailPassState" style="font-size:12px;color:' + (d.noreply_ready ? "#4ade80" : "#f87171") + '">' +
      (d.noreply_ready ? "saved" : "not set – until it is, mails are still sent as Kartavya so nothing is lost") + "</span></div>" +
      '<div style="display:flex;gap:8px;margin-bottom:10px"><input id="mailPass" type="password" autocomplete="new-password" placeholder="Password of ' + esc(d.noreply_user) + '" style="flex:1;padding:6px 8px;border-radius:8px;border:1px solid rgba(128,128,128,.4);background:transparent;color:inherit">' +
      '<button class="btn sm primary" data-mailpass="1">Save</button></div>' +
      '<div style="margin-bottom:4px"><b>Send a test mail</b></div>' +
      '<div style="display:flex;gap:8px;margin-bottom:6px"><input id="mailTo" type="text" value="' + esc(d.old_user || "") + '" placeholder="Send the test to" style="flex:1;padding:6px 8px;border-radius:8px;border:1px solid rgba(128,128,128,.4);background:transparent;color:inherit"></div>' +
      '<div style="display:flex;gap:8px"><button class="btn sm ghost" data-mailtest="current">Test (current setting)</button><button class="btn sm ghost" data-mailtest="noreply">Test as noreply</button></div>' +
      '<div id="mailTestOut" style="margin-top:8px;font-size:12px;opacity:.9"></div></div></div>';
  }
  async function mailIdRefresh() {
    try { mailLast = await (await fetch("/ops/mail-identity", { credentials: "same-origin" })).json(); mailIdPaint(); } catch (e) { /* chip keeps its last text */ }
  }
  function mailIdInit() {
    const b = document.getElementById("pcMail"); if (!b) return;
    b.onclick = async () => { await mailIdRefresh(); if (mailLast) RMS.modal("Mail sender", mailIdHtml(mailLast), { width: 480, icon: "mail" }); };
    mailIdRefresh();
    setInterval(() => { if (!document.hidden) mailIdRefresh(); }, 60000);
  }
  document.addEventListener("click", async (ev) => {
    const sv = ev.target && ev.target.closest ? ev.target.closest("[data-mailpass]") : null;
    if (sv) {
      const inp = document.getElementById("mailPass"), st = document.getElementById("mailPassState");
      try {
        const r = await (await fetch("/ops/mail-identity/password", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ password: inp ? inp.value : "" }) })).json();
        if (r && r.ok) { mailLast = r; if (inp) inp.value = ""; if (st) { st.textContent = "saved"; st.style.color = "#4ade80"; } }
        else if (st) { st.textContent = (r && r.error) || "could not save"; st.style.color = "#f87171"; }
      } catch (e) { if (st) { st.textContent = "could not reach the server"; st.style.color = "#f87171"; } }
      return;
    }
    const ts = ev.target && ev.target.closest ? ev.target.closest("[data-mailtest]") : null;
    if (ts) {
      const out = document.getElementById("mailTestOut"), to = document.getElementById("mailTo");
      if (out) { out.style.color = ""; out.textContent = "Sending…"; }
      try {
        const r = await (await fetch("/ops/mail-identity/test", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ to: to ? to.value : "", as_noreply: ts.dataset.mailtest === "noreply" }) })).json();
        if (out) {
          out.style.color = r && r.ok ? "#4ade80" : "#f87171";
          out.textContent = r && r.ok ? "Sent to " + r.to + " from " + r.sent_as + (r.note_added ? " (with the note)" : "") + ". Check that inbox (and Junk)." : ((r && r.error) || "Failed");
        }
      } catch (e) { if (out) { out.style.color = "#f87171"; out.textContent = "Could not reach the server: " + e.message; } }
      return;
    }
    const b = ev.target && ev.target.closest ? ev.target.closest("[data-mailid]") : null;
    if (!b) return;
    try {
      const r = await (await fetch("/ops/mail-identity", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ mode: b.dataset.mailid }) })).json();
      if (r && r.ok) {
        mailLast = r; mailIdPaint();
        document.querySelectorAll("[data-mailid]").forEach((x) => { x.className = "btn sm " + (x.dataset.mailid === r.mode ? "primary" : "ghost"); });
      } else popup("Mail sender", (r && r.error) || "Could not change it", false);
    } catch (e) { popup("Mail sender", "Could not reach the server: " + e.message, false); }
  });

  function tcsDetailHtml() {
    const d = tcsLast || { state: "unknown", holders: [], upcoming: [] };
    const badge = d.state === "free" ? ["#4ade80", "Free"] : d.state === "busy" ? ["#fbbf24", "In use"] : d.state === "clash" ? ["#f87171", "Clash"] : ["#9ca3af", "Unknown"];
    let h = '<div style="font-size:13px;line-height:1.6"><div style="margin-bottom:10px">Status: <b style="color:' + badge[0] + '">' + badge[1] + "</b></div>";
    h += eclRowHtml(eclLast);
    h += mcxModeHtml(d.download_mode);
    if (d.holders && d.holders.length) {
      h += '<div style="margin-bottom:6px;opacity:.7">Using the login now</div>';
      d.holders.forEach((x) => { h += '<div style="padding:6px 10px;border:1px solid rgba(128,128,128,.3);border-radius:8px;margin-bottom:6px"><b>' + esc(x.name) + "</b><br><span style=\"opacity:.75\">started " + esc(x.since || "?") + (x.elapsed_s != null ? " \u00b7 running " + tcsMin(tcsLive(x)) : "") + "</span></div>"; });
      if (d.state === "clash") h += '<div style="color:#f87171;margin:6px 0">Two processes are logged in together. The second login can kick the first one out of its download. Wait for one to finish, or stop one.</div>';
    } else {
      h += '<div style="margin-bottom:6px">Nobody is using it. <b>Next:</b> ' + esc(tcsWhenText(d.next)) + "</div>";
    }
    if (d.upcoming && d.upcoming.length) {
      const kindTxt = { auto: ["automatic", "#60a5fa"], scheduler: ["scheduler", "#a78bfa"], manual: ["manual window", "#fbbf24"] };
      h += '<div style="margin:10px 0 4px;opacity:.7">Coming up today</div>';
      d.upcoming.forEach((x) => {
        const k = kindTxt[x.kind] || kindTxt.auto;
        h += '<div style="display:flex;gap:8px;align-items:baseline;padding:2px 0"><span style="min-width:44px;font-variant-numeric:tabular-nums">' + esc(x.at) + '</span><span style="flex:1">' + esc(x.name) +
          (x.note ? ' <span style="opacity:.6">\u00b7 ' + esc(x.note) + "</span>" : "") + '</span><span style="font-size:11px;padding:1px 8px;border-radius:999px;border:1px solid ' + k[1] + ";color:" + k[1] + '">' + k[0] + "</span></div>";
      });
    }
    h += '<div style="margin-top:12px;opacity:.6;font-size:12px">Manual windows are when a person is expected to download the MCX file for that run. A download started by hand shows here the moment it starts.</div></div>';
    return h;
  }
  function tcsInit() {
    const b = $("#pcTcs"); if (!b) return;
    b.onclick = async () => { await Promise.all([tcsRefresh(), eclRefresh()]); RMS.modal("TCS BANCS login (MCX eclear)", tcsDetailHtml(), { width: 520, icon: "plug" }); };
    tcsRefresh();
    if (!tcsTimer) tcsTimer = setInterval(tcsRefresh, 5000);
    if (!tcsTick) tcsTick = setInterval(() => { if (!document.hidden && tcsLast && tcsLast.state === "busy") tcsPaint(); }, 1000);   // stopwatch: +1 s every second
    const fr = $("#pcFrame");
    const hook = () => {
      try {
        fr.contentDocument.addEventListener("click", () => { [300, 1200, 3000, 6000].forEach((ms) => setTimeout(tcsRefresh, ms)); }, true);
      } catch (e) { /* frame not reachable: the 3 s timer still updates the chip */ }
    };
    if (fr) { fr.addEventListener("load", hook); hook(); }
  }

  /* ── Auto-fill CAPTCHA / TOKEN: one button, a small window with the two on/off switches + the balance alert.
        All switches live on the server (/captcha/auto, /captcha/token-auto) and apply to everybody. ── */
  let captchaAuto = { enabled: false, key_configured: false }, tokenAuto = { enabled: true, seed_ok: false };

  function autoPaintBtn() {
    const btn = $("#pcAuto"); if (!btn) return;
    const c = captchaAuto.key_configured && captchaAuto.enabled, t = tokenAuto.enabled;
    btn.title = "Automatic captcha and RSA-token filling. Captcha: " + (!captchaAuto.key_configured ? "no key" : c ? "on" : "off") + " \u00b7 Token: " + (t ? "on" : "off") + ". Click to change.";
  }
  async function autoRefresh() {
    try { captchaAuto = await (await fetch("/captcha/auto")).json(); } catch (e) { /* server not updated yet */ }
    try { tokenAuto = await (await fetch("/captcha/token-auto")).json(); } catch (e) { /* server not updated yet */ }
    autoPaintBtn();
    if ($("#pcAutoWin")) autoWinPaint();
  }
  async function autoPost(url, body) {
    try {
      const d = await (await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })).json();
      if (d.ok === false) popup("Auto-fill", d.error || "Could not change it", false);
      return d;
    } catch (e) { popup("Auto-fill", "Could not reach the server: " + e.message, false); }
  }
  function sw(id, label, on, hint) {
    const b = (v, txt) => '<button class="btn sm ' + (on === v ? "primary" : "ghost") + '" data-sw="' + id + '" data-v="' + (v ? 1 : 0) + '" style="min-width:64px;justify-content:center">' + txt + "</button>";
    return '<div style="border:1px solid var(--line,#2a3342);border-radius:12px;padding:12px 14px;margin-bottom:10px">' +
      '<div style="display:flex;align-items:center;gap:10px"><b style="flex:1">' + label + '</b><span id="' + id + 'St" style="font-size:12px"></span>' + b(true, "On") + b(false, "Off") + "</div>" +
      '<div style="font-size:11.5px;color:var(--text-3,#93a0b4);margin-top:6px;line-height:1.5">' + hint + "</div></div>";
  }
  function autoWinHtml() {
    return '<div id="pcAutoWin">' +
      sw("swCap", "\u26a1 Captcha auto-fill (2Captcha)", captchaAuto.enabled, "<b>On:</b> NMASS and NCDEX captchas are typed in for you by the 2Captcha service (it costs a little money per captcha). <b>Off:</b> a popup asks a person to type every captcha.") +
      sw("swTok", "\ud83d\udd11 Token auto-fill (MCX RSA code)", tokenAuto.enabled, "<b>On:</b> the MCX RSA code is generated by the console from the saved token seed - nobody types it. <b>Off:</b> a popup asks a person for the code (runs with nobody watching, like Live Allocation, will fail while this is Off).") +
      '<div style="border:1px solid var(--line,#2a3342);border-radius:12px;padding:12px 14px">' +
      '<div style="font-weight:650;margin-bottom:4px">\u2709 Low balance e-mail alert</div>' +
      '<div id="balInfo" style="font-size:12px;color:var(--text-3,#93a0b4);line-height:1.6;margin-bottom:10px">Checking the 2Captcha balance\u2026</div>' +
      '<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm ghost" id="balCfg">\u2709 Email To / CC</button><button class="btn sm ghost" id="balCheck">\u21bb Check balance now</button><button class="btn sm primary" id="balTest">\ud83d\udce8 Send me a test e-mail</button></div>' +
      '<div id="balMsg" style="font-size:12px;margin-top:8px"></div></div></div>';
  }
  function autoWinPaint() {
    const set = (id, txt, col) => { const e = $("#" + id); if (e) { e.textContent = txt; e.style.color = col || ""; } };
    set("swCapSt", !captchaAuto.key_configured ? "no key in .env" : captchaAuto.enabled ? "is ON" : "is OFF", captchaAuto.key_configured && captchaAuto.enabled ? "#4ade80" : "#fbbf24");
    set("swTokSt", tokenAuto.enabled ? (tokenAuto.seed_ok ? "is ON" : "ON - seed missing") : "is OFF", tokenAuto.enabled && tokenAuto.seed_ok ? "#4ade80" : "#fbbf24");
    document.querySelectorAll("#pcAutoWin [data-sw]").forEach((b) => {
      const cur = b.dataset.sw === "swCap" ? !!captchaAuto.enabled : !!tokenAuto.enabled, mine = b.dataset.v === "1";
      b.className = "btn sm " + (cur === mine ? "primary" : "ghost");
    });
  }
  async function balLoad() {
    try {
      const b = await (await fetch("/captcha/balance")).json();
      const el = $("#balInfo"); if (!el) return;
      el.innerHTML = (b.balance != null ? "Balance now: <b style=\"color:" + (b.low ? "#f87171" : "#4ade80") + "\">$" + Number(b.balance).toFixed(2) + "</b> (checked " + esc((b.checked_at || "").slice(11, 16)) + ")" : "Not checked yet") +
        " \u00b7 alert at or below <b>$" + Number(b.limit).toFixed(2) + "</b> \u00b7 checked every hour<br>To: " + esc(b.to || "\u2014 not set") + " \u00b7 CC: " + esc(b.cc || "\u2014") +
        (b.error ? '<br><span style="color:#f87171">Could not read the balance: ' + esc(b.error) + "</span>" : "") + (b.alert_error ? '<br><span style="color:#f87171">Last alert mail failed: ' + esc(b.alert_error) + "</span>" : "");
    } catch (e) { /* ignore */ }
  }
  let autoWinClose = null;
  function autoOpen() {
    autoWinClose = RMS.modal("Auto-fill CAPTCHA / TOKEN", autoWinHtml(), { width: 560, icon: "zap" });
    autoRefresh(); balLoad();
    document.querySelectorAll("#pcAutoWin [data-sw]").forEach((b) => {
      b.onclick = async () => {
        const on = b.dataset.v === "1";
        if (b.dataset.sw === "swCap" && !captchaAuto.key_configured) { popup("Captcha auto-fill", "No 2Captcha key found.\nAdd APIKEY_2CAPTCHA=... to the .env file and restart the server.", false); return; }
        await autoPost(b.dataset.sw === "swCap" ? "/captcha/auto" : "/captcha/token-auto", { enabled: on });
        autoRefresh();
      };
    });
    $("#balCfg").onclick = () => {
      const w = $("#pcFrame").contentWindow;
      // The recipients window belongs to the console inside the page, so it opened UNDER this window and could not be
      // seen. Close this window first - the recipients window then shows on top.
      if (w && typeof w.pxConfig === "function") { try { if (autoWinClose) autoWinClose(); } catch (e) { /* already closed */ } w.pxConfig("captchabal"); } else popup("Balance alert", "The console is still loading - try again in a moment.", false);
    };
    $("#balCheck").onclick = async () => {
      const btn = $("#balCheck"), msg = $("#balMsg");
      btn.disabled = true;
      msg.innerHTML = '<span style="display:inline-block;width:11px;height:11px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:spin .8s linear infinite;vertical-align:-1px;margin-right:6px"></span>Asking 2Captcha for the balance - this can take up to 30 seconds\u2026';
      let d = null;
      try {
        const ac = new AbortController(), tm = setTimeout(() => ac.abort(), 45000);
        d = await (await fetch("/captcha/balance/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", signal: ac.signal })).json();
        clearTimeout(tm);
      } catch (e) {
        msg.textContent = e.name === "AbortError" ? "2Captcha did not answer within 45 seconds - please try again." : "Could not reach the server: " + e.message;
        btn.disabled = false; return;
      }
      btn.disabled = false;
      msg.textContent = d && d.error ? "Could not read the balance: " + d.error
        : d && d.balance != null ? "Balance is $" + Number(d.balance).toFixed(2) + (d.low ? " - LOW, alert mail sent if one was due." : " - fine.") : "No answer - please try again.";
      balLoad();
    };
    $("#balTest").onclick = async () => {
      $("#balMsg").textContent = "Sending\u2026";
      const d = await autoPost("/captcha/balance/test");
      $("#balMsg").style.color = d && d.ok ? "#4ade80" : "#f87171";
      $("#balMsg").textContent = d && d.ok ? "Test e-mail sent to " + d.to.join(", ") + (d.cc.length ? " (cc " + d.cc.join(", ") + ")" : "") + ". It is marked [TEST] and shows the real wording." : (d && d.error) || "Could not send";
    };
  }
  function captchaAutoInit() {
    $("#pcAuto").onclick = autoOpen;
    autoRefresh();
    setInterval(autoRefresh, 30000);
  }


  /* ── CHANGE EMAIL / NUMBER: find a phone / e-mail everywhere, replace it or delete it. Password protected, audited, undo 24 h ── */
  async function cPost(path, body) {
    const r = await fetch("/sched/contacts/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) });
    let d = {}; try { d = await r.json(); } catch (e) { /* no body */ }
    if (!r.ok || d.ok === false) throw new Error(d.error || ("Request failed (" + r.status + ")"));
    return d;
  }
  function cAskPassword() {
    return new Promise((resolve) => {
      const close = RMS.modal("Change email / number",
        '<div class="card-sub" style="margin-bottom:10px">Enter the console password to continue.</div>' +
        '<div id="cpErr" style="color:var(--err);font-size:12.5px;min-height:18px;margin-bottom:6px"></div>' +
        '<input type="password" id="cpIn" class="f-input" style="width:100%;height:42px;box-sizing:border-box" autocomplete="new-password" placeholder="Password">' +
        '<div style="display:flex;justify-content:flex-end;gap:8px;margin-top:12px"><button class="btn ghost" id="cpNo">Cancel</button><button class="btn primary" id="cpOk">Continue</button></div>',
        { width: 420, icon: "settings" });
      const go = async () => {
        const v = $("#cpIn").value; if (!v) return;
        try { await cPost("history", { _password: v }); close(); resolve(v); }
        catch (e) { $("#cpErr").textContent = e.message; $("#cpIn").select(); }
      };
      $("#cpOk").onclick = go; $("#cpIn").onkeydown = (e) => { if (e.key === "Enter") go(); };
      $("#cpNo").onclick = () => { close(); resolve(null); }; $("#cpIn").focus();
    });
  }
  async function contactsOpen() {
    let pw = "";
    try {
      const info = await (await fetch("/sched/contacts/info", { credentials: "same-origin" })).json();
      if (info.needs_password) { pw = await cAskPassword(); if (pw === null) return; }
    } catch (e) { popup("Change email / number", "Could not reach the server: " + e.message, false); return; }
    const inp = "width:100%;box-sizing:border-box;height:38px;padding:0 10px;border-radius:8px;border:1px solid var(--line,#2a3342);background:var(--panel2,#0f141c);color:inherit";
    const close = RMS.modal("Change email / number",
      '<div class="card-sub" style="margin-bottom:10px">Finds the number / e-mail in <b>every process, scheduler alert, card and credential</b>. Nothing changes until you tick the places and confirm.</div>' +
      '<div style="display:flex;gap:16px;margin-bottom:10px;font-weight:600"><label><input type="radio" name="cKind" value="phone" checked> Phone number</label><label><input type="radio" name="cKind" value="email"> Email</label></div>' +
      '<div style="display:flex;gap:16px;margin-bottom:10px;font-weight:600"><label><input type="radio" name="cMode" value="replace" checked> Replace with a new one</label><label style="color:var(--err)"><input type="radio" name="cMode" value="delete"> Delete only (add nothing)</label></div>' +
      '<label class="card-sub">Number / email to replace (leaving)</label><input id="cOld" style="' + inp + ';margin-bottom:8px" placeholder="9812345678">' +
      '<div id="cNewBox"><label class="card-sub">New number / email (the name after # is kept unless you type one below)</label><input id="cNew" style="' + inp + ';margin-bottom:8px" placeholder="9876543210">' +
      '<label class="card-sub">New name (optional)</label><input id="cName" style="' + inp + ';margin-bottom:8px" placeholder="e.g. Ravi"></div>' +
      '<div style="display:flex;gap:8px;margin:8px 0"><button class="btn primary" id="cFind">🔍 Find all places</button><button class="btn ghost" id="cHist">History / Undo</button></div>' +
      '<div id="cOut" class="card-sub" style="max-height:300px;overflow:auto"></div>',
      { width: 720, icon: "mail" });
    const kind = () => document.querySelector('input[name="cKind"]:checked').value;
    const mode = () => document.querySelector('input[name="cMode"]:checked').value;
    let found = [];
    const sync = () => { $("#cNewBox").style.display = mode() === "delete" ? "none" : ""; $("#cOld").placeholder = kind() === "phone" ? "9812345678" : "name@mastertrust.co.in"; $("#cNew").placeholder = kind() === "phone" ? "9876543210" : "new.name@mastertrust.co.in"; paintApply(); };
    document.querySelectorAll('input[name="cKind"],input[name="cMode"]').forEach((r) => (r.onchange = sync));
    function paintApply() {
      const b = $("#cApply"); if (!b) return;
      const n = document.querySelectorAll(".cChk:checked").length;
      b.textContent = (mode() === "delete" ? "Delete from " : "Replace in ") + n + " place" + (n === 1 ? "" : "s");
      b.disabled = !n;
    }
    $("#cFind").onclick = async () => {
      $("#cOut").innerHTML = "Searching…";
      try {
        found = (await cPost("scan", { _password: pw, kind: kind(), old: $("#cOld").value })).items;
        if (!found.length) { $("#cOut").innerHTML = "<b>Not found anywhere</b> - nothing uses this " + (kind() === "phone" ? "number" : "e-mail") + "."; return; }
        $("#cOut").innerHTML = '<div style="margin-bottom:6px"><b>' + found.length + ' place' + (found.length === 1 ? "" : "s") + ' found</b> - untick any you want to keep.</div>' +
          '<table style="width:100%;border-collapse:collapse;font-size:12.5px"><tr style="text-align:left;opacity:.7"><th></th><th>Where</th><th>Field</th><th>Entries</th></tr>' +
          found.map((f, i) => '<tr style="border-top:1px solid var(--line,#2a3342)"><td><input type="checkbox" class="cChk" data-i="' + i + '" checked></td><td>' + esc(f.where) + '</td><td>' + esc(f.field) + '</td><td>' + f.count + "</td></tr>").join("") +
          '</table><div style="margin-top:10px;text-align:right"><button class="btn primary" id="cApply" style="font-weight:700"></button></div>';
        document.querySelectorAll(".cChk").forEach((c) => (c.onchange = paintApply));
        $("#cApply").onclick = apply; paintApply();
      } catch (e) { $("#cOut").innerHTML = '<span style="color:var(--err)">' + esc(e.message) + "</span>"; }
    };
    function apply() {
      const ids = [...document.querySelectorAll(".cChk:checked")].map((c) => found[+c.dataset.i].id);
      // read EVERYTHING now: opening the confirm window replaces this one, so its boxes are gone afterwards
      const del = mode() === "delete", nw = $("#cNew").value.trim(), kd = kind(), oldV = $("#cOld").value, nmV = $("#cName").value;
      if (!del && !nw) { popup("Change email / number", "Type the new number / email - or choose “Delete only”.", false); return; }
      const msg = del ? "Delete " + oldV.trim() + " from " + ids.length + " place(s)? Nothing is added in its place." : "Replace " + oldV.trim() + " with " + nw + " in " + ids.length + " place(s)?";
      const c2 = RMS.modal("Please confirm",
        '<div style="font-size:13.5px;line-height:1.55;margin-bottom:16px">' + esc(msg) + '<br><span class="card-sub">Saved in the audit log. You can undo it for 24 hours.</span></div>' +
        '<div style="display:flex;justify-content:flex-end;gap:8px"><button class="btn ghost" id="cNo2">Cancel</button><button class="btn primary" id="cYes2">' + (del ? "Delete" : "Replace") + "</button></div>", { width: 440, icon: "alert" });
      $("#cNo2").onclick = c2;
      $("#cYes2").onclick = async () => {
        c2();
        try {
          const r = await cPost("replace", { _password: pw, kind: kd, mode: del ? "delete" : "replace", old: oldV, new: nw, new_name: nmV, ids });
          try { close(); } catch (e2) { /* already closed */ }
          popup("Change email / number", (del ? "Deleted" : "Replaced") + " in " + r.changed + " place(s)" + (r.skipped.length ? " (" + r.skipped.length + " skipped)" : "") + ".\nSaved in the audit log - undo is available for 24 hours.", true);
        } catch (e) { popup("Change email / number", e.message, false); }
      };
    }
    $("#cHist").onclick = async () => {
      $("#cOut").innerHTML = "Loading…";
      try {
        const h = (await cPost("history", { _password: pw })).items;
        $("#cOut").innerHTML = !h.length ? "No changes yet." : '<table style="width:100%;border-collapse:collapse;font-size:12.5px"><tr style="text-align:left;opacity:.7"><th>When</th><th>Who</th><th>Change</th><th>Places</th><th></th></tr>' +
          h.map((x) => '<tr style="border-top:1px solid var(--line,#2a3342)"><td>' + esc(x.ts.replace("T", " ")) + "</td><td>" + esc(x.user) + "</td><td>" + esc(x.old) + (x.new ? " → " + esc(x.new) : " → (deleted)") + "</td><td>" + x.places + "</td><td>" +
            (x.undone ? "undone" : x.can_undo ? '<button class="btn sm ghost cUndo" data-id="' + esc(x.change_id) + '">Undo</button>' : "") + "</td></tr>").join("") + "</table>";
        document.querySelectorAll(".cUndo").forEach((b) => (b.onclick = async () => {
          try { const r = await cPost("undo", { _password: pw, change_id: b.dataset.id }); close(); popup("Change email / number", "Undone - restored " + r.restored + " place(s)" + (r.skipped.length ? ", " + r.skipped.length + " left as they are (changed again since)" : "") + ".", true); }
          catch (e) { popup("Change email / number", e.message, false); }
        }));
      } catch (e) { $("#cOut").innerHTML = '<span style="color:var(--err)">' + esc(e.message) + "</span>"; }
    };
    sync();
  }

  /* ── Upload Common Files: strictly today's HOLDING + RISK_REPORT ── */
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function popup(title, msg, ok) {
    const close = RMS.modal(title,
      '<div style="text-align:center;padding:6px 4px 2px"><div style="font-size:40px;line-height:1.1">' + (ok ? "✅" : "⚠️") + "</div>" +
      '<div style="margin:12px 0 4px;font-size:13.5px;line-height:1.5;word-break:break-word;white-space:pre-line">' + esc(msg) + "</div>" +
      '<button class="btn primary" id="pcOk" style="margin-top:14px;min-width:120px;justify-content:center">OK</button></div>',
      { width: 440, icon: ok ? "check" : "alert" });
    $("#pcOk").onclick = close;
    $("#pcOk").focus();
    if (ok) setTimeout(() => { try { close(); } catch (e) { /* already closed */ } }, 4000);
  }

  /* ── Get files tab: any date range of HOLDING / RISK_REPORT, from COMMON FILES (+ its dated backup) and the database ── */
  function getFilesHtml() {
    const iso = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    const t = new Date(), w = new Date(); w.setDate(w.getDate() - 7);
    const inp = "background:var(--panel2,#0f141c);color:inherit;border:1px solid var(--line,#2a3342);border-radius:8px;padding:6px 8px;color-scheme:dark";
    return '<div class="card-sub" style="margin-bottom:10px">Pick a date range and the files you want. Files come from <b>COMMON FILES</b> (including its dated backup folders); the table also shows whether each one is <b>backed up in the database</b>. If a file is no longer on disk, it is downloaded from the database.</div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:end;margin-bottom:10px">' +
      '<label class="card-sub">From<br><input type="date" id="pcgFrom" value="' + iso(w) + '" style="' + inp + '"></label>' +
      '<label class="card-sub">To<br><input type="date" id="pcgTo" value="' + iso(t) + '" style="' + inp + '"></label>' +
      '<label style="display:flex;gap:6px;align-items:center;font-weight:600"><input type="checkbox" id="pcgRisk" checked> RISK REPORT</label>' +
      '<label style="display:flex;gap:6px;align-items:center;font-weight:600"><input type="checkbox" id="pcgHold" checked> HOLDING</label>' +
      '<button class="btn sm primary" id="pcgFind" style="font-weight:700">🔍 Find files</button></div>' +
      '<div id="pcgOut" class="card-sub" style="min-height:40px">Choose dates and click <b>Find files</b>.</div>';
  }

  function wireGetFiles() {
    const kinds = () => [$("#pcgRisk").checked ? "RISK_REPORT" : "", $("#pcgHold").checked ? "HOLDING" : ""].filter(Boolean).join(",");
    const fmtSize = (n) => n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";
    const dl = (url, name) => { const a = document.createElement("a"); a.href = url; a.download = name || ""; document.body.appendChild(a); a.click(); a.remove(); };
    const badge = (on, yes, no) => on ? '<span class="badge ok">' + yes + "</span>" : '<span class="badge warn">' + no + "</span>";
    $("#pcgFind").onclick = async () => {
      const f = $("#pcgFrom").value, t = $("#pcgTo").value, k = kinds();
      if (!f) { $("#pcgOut").textContent = "Pick a From date."; return; }
      if (!k) { $("#pcgOut").textContent = "Tick RISK REPORT and/or HOLDING."; return; }
      $("#pcgOut").textContent = "Searching…";
      let d;
      try {
        d = await (await fetch("/common/range?frm=" + f + "&to=" + (t || f) + "&kinds=" + k, { credentials: "same-origin" })).json();
      } catch (e) { $("#pcgOut").innerHTML = '<span style="color:var(--err)">' + esc(e.message) + "</span>"; return; }
      if (d.error) { $("#pcgOut").innerHTML = '<span style="color:var(--err)">' + esc(d.error) + "</span>"; return; }
      if (d.detail) { $("#pcgOut").innerHTML = '<span style="color:var(--err)">' + esc(d.detail) + "</span>"; return; }
      const rows = d.rows || [];
      if (!rows.length) { $("#pcgOut").textContent = "No files found for those dates (neither on disk nor in the database)."; return; }
      const nDb = rows.filter((r) => r.db).length, nDisk = rows.filter((r) => r.disk).length;
      const body = rows.map((r) =>
        "<tr><td>" + esc(r.date.split("-").reverse().join("-")) + "</td><td><b>" + esc(r.kind.replace("_", " ")) + "</b></td>" +
        "<td>" + badge(r.disk, "On disk", "Not on disk") + "</td><td>" + badge(r.db, "In database", "Not in database") + "</td>" +
        "<td style='text-align:right'>" + esc(fmtSize(r.size)) + "</td>" +
        "<td style='text-align:right'><a href='/common/get?name=" + encodeURIComponent(r.name) + "' download='" + esc(r.name) + "' title='Download " + esc(r.name) + "' " +
        "style='display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:8px;border:1px solid var(--line,#2a3342);color:inherit;text-decoration:none'>" +
        RMS.icon("download") + "</a></td></tr>").join("");
      $("#pcgOut").innerHTML =
        '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap">' +
        "<span><b>" + rows.length + "</b> file(s) · on disk <b>" + nDisk + "</b> · in database <b>" + nDb + "</b>" +
        (nDb < rows.length ? ' · <span style="color:var(--warn,#fbbf24)">' + (rows.length - nDb) + " not backed up in the database</span>" : "") + "</span>" +
        '<button class="btn sm primary" id="pcgZip" style="font-weight:700">⬇️ Download all (ZIP)</button></div>' +
        '<div style="max-height:300px;overflow:auto"><table class="htable"><thead><tr><th>Date</th><th>File</th><th>Disk</th><th>Database</th><th style="text-align:right">Size</th><th></th></tr></thead><tbody>' +
        body + "</tbody></table></div>" +
        (d.db_error ? '<div style="color:var(--err);margin-top:6px">Database check failed: ' + esc(d.db_error) + "</div>" : "");
      $("#pcgZip").onclick = () => dl("/common/zip?frm=" + f + "&to=" + (t || f) + "&kinds=" + k);
    };
  }

  async function openCommon() {
    let st;
    try { st = await (await fetch("/common/status", { credentials: "same-origin" })).json(); }
    catch (e) { popup("Upload Common Files", "Could not reach the server: " + e.message, false); return; }
    if (!st.items) { popup("Upload Common Files", "The server has not been updated with this feature yet. Copy the new api.py to the live folder and restart the console.", false); return; }
    let fs = {};
    try { fs = await (await fetch("/common/ftp/status", { credentials: "same-origin" })).json(); } catch (e) { fs = {}; }
    const ftpLine = (f) => {
      if (!f || f.configured === undefined) return "";
      if (!f.configured) return "Automatic fetch from the FTP is not set up yet (COMMON_FTP_* in .env). Uploading by hand works as always.";
      const per = Object.keys(f.files || {}).map((n) => { const x = f.files[n] || {};
        const bar = (x.status === "downloading" && x.pct != null)
          ? '<div style="height:8px;margin:4px 0 6px;border-radius:5px;background:rgba(127,127,127,.25);overflow:hidden"><div style="height:100%;width:' + x.pct + '%;background:#4f9dff;transition:width .8s"></div></div>' : "";
        return esc(n) + ": " + esc(x.detail || "") + " (" + esc(x.at || "") + ")" + bar; }).join("<br>");
      // f.when = the live schedule of "COMMON FILES FTP FETCH" (changes as soon as the time is changed in Schedules);
      // f.window (.env 07:30-08:15) is only the old built-in loop and is shown when there is no schedule.
      const when = f.when ? "runs " + esc(f.when) : (f.window ? "runs every morning " + esc(f.window) : "has no schedule set (add one in Schedules)");
      return (f.enabled ? "Automatic fetch from the FTP " + when + " and skips a file you already uploaded. " : "Automatic fetch is switched off. ") +
        (f.running ? "<b>Fetching now…</b> " : "") + (f.message ? esc(f.message) + ". " : "") + (per ? "<br>" + per : "");
    };
    const rows = (st.items || []).map((i) =>
      "<tr><td><b>" + esc(i.name) + "</b></td><td style='text-align:right'>" +
      (i.present
        ? '<span class="badge ok">Present · ' + esc(i.modified) + "</span>" +
          (i.source === "FTP" ? ' <span class="badge" title="Fetched automatically from the FTP" style="background:rgba(168,85,247,.16);color:#c084fc;border:1px solid rgba(168,85,247,.5)">⚡ Auto-fetched</span>'
            : i.source === "Manual" ? ' <span class="badge" title="' + esc("Uploaded by " + (i.source_by || "a user")) + '" style="background:rgba(56,189,248,.14);color:#38bdf8;border:1px solid rgba(56,189,248,.5)">✋ Uploaded by hand</span>' : "") +
          ' <a href="/common/download?name=' + encodeURIComponent(i.name) + '" download="' + esc(i.name) + '" title="Download ' + esc(i.name) + ' to this computer" ' +
          'style="display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;margin-left:8px;border-radius:8px;border:1px solid var(--border,#2a3342);color:inherit;text-decoration:none;vertical-align:middle">' +
          RMS.icon("download") + "</a>"
        : '<span class="badge warn">Missing</span>') + "</td></tr>").join("");
    const tabBtn = (id, label, on) =>
      '<button class="btn sm ' + (on ? "primary" : "ghost") + '" data-pctab="' + id + '" style="font-weight:700">' + label + "</button>";
    const close = RMS.modal("Upload Common Files",
      '<div style="display:flex;gap:8px;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid var(--line,#2a3342)">' +
      tabBtn("up", "⬆️ Upload", true) + tabBtn("other", "🗂️ Other files", false) + tabBtn("get", "📦 Get files", false) + "</div>" +
      '<div id="pcTabUp">' +
      '<div class="card-sub" style="margin-bottom:10px">Only <b>today\'s</b> HOLDING and RISK_REPORT files are accepted, named exactly as below. Anything else is rejected. An existing file of the same name is replaced.</div>' +
      '<table class="htable"><tbody>' + rows + "</tbody></table>" +
      '<div id="pcFtpLine" class="card-sub" style="margin-top:8px;line-height:1.5">' + ftpLine(fs) + "</div>" +
      (fs.configured ? '<button class="btn" id="pcFtpGo" style="width:100%;justify-content:center;height:38px;margin-top:8px">📥 Fetch from FTP now</button>' : "") +
      '<input type="file" id="pcCommonFile" accept=".csv" multiple style="display:none">' +
      '<button class="btn primary" id="pcCommonPick" style="width:100%;justify-content:center;height:44px;margin-top:12px">⬆️ Choose file(s) to upload</button>' +
      '<div id="pcCommonMsg" class="card-sub" style="min-height:18px;margin-top:8px"></div></div>' +
      '<div id="pcTabOther" style="display:none"><div class="card-sub">Loading…</div></div>' +
      '<div id="pcTabGet" style="display:none">' + getFilesHtml() + "</div>",
      { width: 640, icon: "download" });
    document.querySelectorAll("[data-pctab]").forEach((b) => {
      b.onclick = () => {
        const tab = b.getAttribute("data-pctab");
        $("#pcTabUp").style.display = tab === "up" ? "" : "none";
        $("#pcTabOther").style.display = tab === "other" ? "" : "none";
        $("#pcTabGet").style.display = tab === "get" ? "" : "none";
        document.querySelectorAll("[data-pctab]").forEach((x) => {
          x.className = "btn sm " + (x === b ? "primary" : "ghost");
        });
        if (tab === "get" && !getBooted) { getBooted = true; wireGetFiles(); }
        if (tab === "other") loadOther();
      };
    });
    // ---- "Other files": any file kept in COMMON FILES\OTHER FILES for the processes that need it later ----
    const kbs = (n) => (n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB");
    async function loadOther(msg) {
      const box = $("#pcTabOther"); if (!box) return;
      let d = {};
      try { d = await (await fetch("/common/other", { credentials: "same-origin" })).json(); }
      catch (e) { box.innerHTML = '<span style="color:var(--err)">' + esc(e.message) + "</span>"; return; }
      const m = d.mtfposition || {};
      const mt = '<div class="card-sub" style="margin-bottom:10px"><b>' + esc(m.name || "MTFPOSITION") + "</b>: " +
        (m.present ? '<span class="badge ok">Present · ' + esc(m.time || "") + "</span>" + (m.source === "FTP" ? " ⚡ auto-fetched" : m.source === "Manual" ? " ✋ by hand" : "")
          : m.fetching ? '<span class="badge warn"><span class="rms-spin"></span>Checking the FTP / downloading…</span>'
          : '<span class="badge warn">Missing</span> fetched automatically at 09:15 by MTF CONCENTRATION' + (m.detail ? " · last try" + (m.at ? " " + esc(m.at) : "") + ": " + esc(m.detail) : "")) +
        (!m.present && m.configured && !m.fetching ? ' <button class="btn sm" id="pcMtfGo" style="margin-left:6px">📥 Fetch now</button>' : "") + "</div>";
      const rows = (d.files || []).map((f) =>
        "<tr><td style='word-break:break-all'><b>" + esc(f.name) + "</b><div class='card-sub'>" + kbs(f.size) + " · " + esc(f.time) + (f.by ? " · " + esc(f.by) : "") + "</div></td>" +
        "<td style='text-align:right;white-space:nowrap'><a href='/common/other/download?name=" + encodeURIComponent(f.name) + "' download title='Download' style='color:inherit;text-decoration:none;margin-right:10px'>⬇</a>" +
        "<a href='#' data-pcdel='" + esc(f.name) + "' title='Delete' style='color:var(--err);text-decoration:none'>🗑</a></td></tr>").join("");
      box.innerHTML = mt +
        '<div class="card-sub" style="margin-bottom:8px">Keep any file here (any name, any day). It stays in <b>COMMON FILES\\OTHER FILES</b> until you delete it, so later processes can pick it up - for example <b>EXCEPTION.xlsx</b> for MTF CONCENTRATION. A file with the same name is replaced.</div>' +
        (rows ? '<table class="htable"><tbody>' + rows + "</tbody></table>" : '<div class="card-sub" style="padding:8px 0">No files here yet.</div>') +
        '<input type="file" id="pcOtherFile" multiple style="display:none">' +
        '<button class="btn primary" id="pcOtherPick" style="width:100%;justify-content:center;height:44px;margin-top:12px">⬆️ Choose file(s) to keep</button>' +
        '<div id="pcOtherMsg" class="card-sub" style="min-height:18px;margin-top:8px">' + (msg || "") + "</div>";
      // follow one fetch (started here, or already running on the server, e.g. the 09:15 timer): spinner while it works, then the RESULT
      const watchMtf = (beforeAt) => {
        const t0 = Date.now(); let seen = false;
        const tick = async () => {
          if (!$("#pcTabOther")) return;                                      // the window was closed
          let f = {};
          try { f = (await (await fetch("/common/other", { credentials: "same-origin" })).json()).mtfposition || {}; } catch (e) {}
          if (f.fetching) seen = true;
          const finished = !f.fetching && (seen || f.present || (f.at && f.at !== beforeAt) || Date.now() - t0 > 8000);
          if (!finished && Date.now() - t0 < 5 * 60 * 1000) {
            const msg = $("#pcOtherMsg");
            if (msg) msg.innerHTML = '<span class="rms-spin"></span><b>Checking the FTP for ' + esc(f.name || "MTFPOSITION") + "…</b> " + Math.round((Date.now() - t0) / 1000) + " s - a big file can take a minute or two.";
            setTimeout(tick, 1500); return;
          }
          const good = f.present || f.status === "downloaded" || f.status === "present";
          const wait = f.status === "not on ftp" || f.status === "being written";
          const line = good ? '<span style="color:var(--ok,#34d399)">✔ ' + esc(f.name || "MTFPOSITION") + " is in COMMON FILES now" + (f.detail ? " - " + esc(f.detail) : "") + ".</span>"
            : wait ? '<span style="color:var(--amber,#fbbf24)">⏳ ' + esc(f.detail || f.status) + ". Try again in a few minutes.</span>"
            : '<span style="color:var(--err)">✗ ' + esc(f.detail || "the fetch did not finish - see the console log") + "</span>";
          loadOther(line);
        };
        setTimeout(tick, 1200);
      };
      if (m.fetching) { const msg = $("#pcOtherMsg"); if (msg) msg.innerHTML = '<span class="rms-spin"></span><b>A fetch is running…</b>'; watchMtf(m.at || ""); }
      if ($("#pcMtfGo")) $("#pcMtfGo").onclick = async () => {
        const b = $("#pcMtfGo"), before = m.at || "";
        b.disabled = true; b.style.opacity = ".7"; b.innerHTML = '<span class="rms-spin"></span>Fetching… please wait';
        $("#pcOtherMsg").innerHTML = '<span class="rms-spin"></span><b>Checking the FTP for ' + esc(m.name || "MTFPOSITION") + "…</b>";
        let r = {};
        try { r = await (await fetch("/common/mtfposition/fetch", { method: "POST", credentials: "same-origin" })).json(); } catch (e) { r = { ok: false, error: e.message }; }
        if (!r.ok) { loadOther('<span style="color:var(--err)">✗ ' + esc(r.error || "could not start the fetch") + "</span>"); return; }
        watchMtf(before);
      };
      $("#pcOtherPick").onclick = () => $("#pcOtherFile").click();
      $("#pcOtherFile").onchange = async () => {
        const list = Array.from($("#pcOtherFile").files || []); if (!list.length) return;
        $("#pcOtherMsg").innerHTML = "Uploading " + list.length + " file(s)…";
        const fd = new FormData(); list.forEach((f) => fd.append("files", f));
        try {
          const r = await (await fetch("/common/other/upload", { method: "POST", body: fd, credentials: "same-origin" })).json();
          const note = (r.saved && r.saved.length ? '<span style="color:var(--ok,#34d399)">✔ Saved: ' + r.saved.map(esc).join(", ") + "</span>" : "") +
            (r.rejected && r.rejected.length ? '<br><span style="color:var(--err)">' + r.rejected.map(esc).join("<br>") + "</span>" : "");
          loadOther(note);
        } catch (e) { $("#pcOtherMsg").innerHTML = '<span style="color:var(--err)">' + esc(e.message) + "</span>"; }
      };
      box.querySelectorAll("[data-pcdel]").forEach((a) => a.onclick = (ev) => {
        ev.preventDefault();
        const n = a.getAttribute("data-pcdel");
        $("#pcOtherMsg").innerHTML = "Delete <b>" + esc(n) + "</b>? Console password: " +
          '<input type="password" id="pcDelPw" style="margin:0 6px;padding:4px 8px;border-radius:7px;border:1px solid var(--line,#2a3342);background:transparent;color:inherit"> ' +
          '<button class="btn sm" id="pcDelGo" style="background:var(--err);color:#fff">Delete</button> <button class="btn sm ghost" id="pcDelNo">Cancel</button>';
        $("#pcDelPw").focus();
        $("#pcDelNo").onclick = () => { $("#pcOtherMsg").innerHTML = ""; };
        $("#pcDelGo").onclick = async () => {
          const r = await (await fetch("/common/other/delete", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: n, password: $("#pcDelPw").value }) })).json().catch(() => ({}));
          loadOther(r.ok ? '<span style="color:var(--ok,#34d399)">✔ Deleted ' + esc(n) + "</span>" : '<span style="color:var(--err)">' + esc(r.error || "failed") + "</span>");
        };
      });
    }
    let getBooted = false;
    if ($("#pcFtpGo")) $("#pcFtpGo").onclick = async () => {
      const goBtn = $("#pcFtpGo"), goTxt = goBtn.innerHTML;
      goBtn.disabled = true; goBtn.style.opacity = ".7";
      goBtn.innerHTML = '<span class="rms-spin"></span>Fetching… please wait';          // spinner stays for the whole fetch
      const unbusy = () => { goBtn.disabled = false; goBtn.style.opacity = ""; goBtn.innerHTML = goTxt; };
      let r = {};
      try { r = await (await fetch("/common/ftp/fetch", { method: "POST", credentials: "same-origin" })).json(); } catch (e) { r = { ok: false, error: e.message }; }
      if (!r.ok) { $("#pcFtpLine").innerHTML = '<span style="color:var(--err)">' + esc(r.error || "Could not start the fetch") + "</span>"; unbusy(); return; }
      $("#pcFtpLine").innerHTML = "<b>Fetching from the FTP…</b> big files can take a minute or two.";
      const t0 = Date.now();
      const tick = async () => {
        let f = {};
        try { f = await (await fetch("/common/ftp/status", { credentials: "same-origin" })).json(); } catch (e) {}
        const el = $("#pcFtpLine"); if (!el) return;                       // window was closed
        el.innerHTML = ftpLine(f) || "<b>Fetching from the FTP…</b>";
        if (f.running && Date.now() - t0 < 30 * 60 * 1000) { setTimeout(tick, 1500); return; }
        close(); await openCommon();                                        // reopen so the Present / Missing badges are fresh
        const l2 = $("#pcFtpLine");
        if (l2) {                                                           // one short result line
          const fl = f.files || {}, got = Object.keys(fl).filter((n) => (fl[n] || {}).status === "downloaded");
          l2.innerHTML = ftpLine(f) || (got.length ? '<span style="color:var(--ok,#34d399)">✔ Downloaded: ' + got.map(esc).join(", ") + "</span>"
            : '<span style="color:var(--ok,#34d399)">✔ Both files are already here - nothing to download.</span>');
        }
      };
      setTimeout(tick, 2500);
    };
    $("#pcCommonPick").onclick = () => $("#pcCommonFile").click();
    $("#pcCommonFile").onchange = async () => {
      const list = Array.from($("#pcCommonFile").files || []);
      if (!list.length) return;
      const names = (st.items || []).map((i) => i.name.toLowerCase());
      const bad = list.filter((f) => !names.includes(f.name.toLowerCase()));
      if (bad.length) {
        const today = (st.items[0].name.match(/(\d{2})(\d{2})(\d{4})/) || []).slice(1).join("-");
        close();
        popup("Not today's file", bad.map((f) => {
          const m = f.name.match(/^(HOLDING|RISK_REPORT)_(\d{2})(\d{2})(\d{4})\.csv$/i);
          return m ? f.name + " is dated " + m[2] + "-" + m[3] + "-" + m[4] + ". Only today's file (" + today + ") is accepted."
                   : f.name + " is not allowed. Only today's HOLDING_" + today.replace(/-/g, "") + ".csv and RISK_REPORT_" + today.replace(/-/g, "") + ".csv are accepted.";
        }).join("\n\n"), false);
        return;
      }
      $("#pcCommonPick").disabled = true;
      $("#pcCommonPick").style.opacity = ".5";
      $("#pcCommonMsg").innerHTML =
        '<style>@keyframes pcspin{to{transform:rotate(360deg)}}</style>' +
        '<div style="display:flex;align-items:center;justify-content:center;gap:10px;color:var(--ink);font-weight:600;padding:6px 0">' +
        '<span style="width:20px;height:20px;border:3px solid rgba(255,255,255,.2);border-top-color:var(--accent,#fbbf24);border-radius:50%;display:inline-block;animation:pcspin .8s linear infinite"></span>' +
        "Uploading " + list.length + " file" + (list.length > 1 ? "s" : "") + "…</div>";
      const fd = new FormData();
      list.forEach((f) => fd.append("files", f));
      try {
        const r = await fetch("/common/upload", { method: "POST", body: fd, credentials: "same-origin" });
        const d = await r.json().catch(() => ({}));
        close();
        const saved = d.saved || [], rej = d.rejected || [];
        if (saved.length && !rej.length) popup("Upload successful", saved.join("\n") + "\nsaved to COMMON FILES.", true);
        else if (saved.length) popup("Partly uploaded", "Saved: " + saved.join(", ") + "\n\nRejected:\n" + rej.join("\n"), false);
        else popup("Not uploaded", rej.join("\n") || d.error || ("HTTP " + r.status), false);
      } catch (e) {
        $("#pcCommonPick").disabled = false; $("#pcCommonPick").style.opacity = "";
        $("#pcCommonMsg").innerHTML = '<span style="color:var(--err)">' + esc(e.message) + "</span>";
      }
    };
  }
})();
