/* PROFIT LOSS DERIVATIVE - a small card at the END of the Process Center's "Processing & Reports" row.
   Stores the daily FNO_CALLING_<ddmmyyyy>.csv (fetched from the back-office FTP from 10:30). The data is NEVER shown or downloaded here:
   pick client codes + a date range, press "Search & e-mail" and a password-protected Excel file goes to YOUR e-mail.
   Backend: /pld/* (api.py, core/pl_derivative.py) and the shared /px/* windows (Credentials, Logs) with pipe=pld.
   Injected at serve time (see api.py /legacy); dashboard.html is not modified. */
(function () {
  'use strict';
  if (window.__pldInjected) return;
  window.__pldInjected = true;
  var API = (typeof window.API !== 'undefined' && window.API) ? window.API : '';
  var TITLE = 'PROFIT LOSS DERIVATIVE';
  var PIPE = 'pld';
  var S = { data: null, sig: '', timer: null, msgTimer: null };

  function esc(s) { return String(s == null ? '' : s).replace(/[<>&"']/g, function (c) { return { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function $(id) { return document.getElementById(id); }
  function kb(n) { n = Number(n || 0); return n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
  function get(path) { return fetch(API + path, { cache: 'no-store' }).then(function (r) { return r.json(); }); }
  function post(path, body) {
    return fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { j._status = r.status; return j; }); });
  }
  function ask(what, cb) { if (typeof window.saAskPassword === 'function') window.saAskPassword(what, cb); }
  function hideTip() { var t = $('globalTip'); if (t) t.style.display = 'none'; }
  function modal(t, h) { hideTip(); if (typeof window.saShowModal === 'function') window.saShowModal(t, h); }
  function iso(n) { var d = new Date(Date.now() - (n || 0) * 864e5); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }

  var css = document.createElement('style');
  css.textContent =
    '.pl-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:0 0 12px}' +
    '.pl-kpi{border:1px solid var(--line);border-radius:12px;padding:11px 13px;background:var(--panel-2,rgba(255,255,255,.03));min-width:0}' +
    '.pl-kpi .k{font-size:10px;letter-spacing:.6px;text-transform:uppercase;color:var(--dim)}' +
    '.pl-kpi .v{font-size:20px;font-weight:750;margin-top:3px}' +
    '.pl-kpi .f{font-size:11px;color:var(--muted);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}' +
    '@media(max-width:820px){.pl-kpis{grid-template-columns:repeat(2,1fr)}}' +
    '.pl-ban{margin:0 0 12px;padding:10px 12px;border-radius:9px;font-size:12.5px;line-height:1.5}' +
    '.pl-msg{font-size:12px;margin:0 0 10px;padding:8px 12px;border-radius:9px;border:1px solid var(--line-2)}' +
    '.pl-lbl{font-size:10.5px;letter-spacing:.5px;text-transform:uppercase;color:var(--dim);margin:0 0 5px}' +
    '.pl-in{background:transparent;border:1px solid var(--line-2);border-radius:8px;color:var(--ink);padding:7px 9px;font-size:12.5px;font-family:inherit;width:100%;box-sizing:border-box}' +
    '.pl-box{border:1px solid var(--line);border-radius:12px;padding:14px;margin:0 0 14px;background:var(--panel-2,rgba(255,255,255,.03))}' +
    '.pl-frow{display:flex;gap:8px;align-items:center;padding:4px 0;border-bottom:1px solid var(--line);font-size:12px}' +
    '.pl-frow .n{flex:1;min-width:0;overflow-wrap:anywhere;font-family:var(--mono);font-size:11.5px}';
  document.head.appendChild(css);

  // ───────────────────────── the small card ─────────────────────────
  function grid() {
    var t = $('task-ms15card') || $('task-mcxcash') || $('task-liveallocation');
    if (t && t.parentNode) return t.parentNode;
    var slot = $('physdelSlot');
    return slot ? slot.parentNode : null;
  }
  function build() {
    if ($('task-pld')) return true;
    var g = grid(); if (!g) return false;
    var tile = document.createElement('div');
    tile.className = 'tile'; tile.id = 'task-pld';
    tile.style.cssText = '--tile-accent:#f472b6;cursor:pointer';
    tile.onclick = function () { plOpen(); };
    tile.innerHTML =
      '<div class="tile-icon">📊</div>' +
      '<div class="tile-name">PROFIT LOSS DERIVATIVE <span class="st" id="plChip">idle</span></div>' +
      '<div class="tile-desc">Keeps the daily FNO_CALLING file (fetched at 10:30). Pick client codes and dates, press Search - the data is e-mailed to you, password protected. Nothing is shown on screen.</div>' +
      '<div class="tile-desc" id="plMini" style="font-family:var(--mono);font-size:10.5px;color:var(--dim)">Checking…</div>' +
      '<div class="tile-actions"><button class="tbtn" style="background:#f472b6;color:#2a0516" onclick="event.stopPropagation();plOpen()" data-tip="Open PROFIT LOSS DERIVATIVE: search by client + dates (answer comes by e-mail), fetch / upload a day, credentials, logs.">Open</button></div>';
    g.appendChild(tile);
    return true;
  }

  function modalOpen() {
    var t = $('saModalTitle'), m = $('saModal');
    return !!(t && m && m.classList.contains('show') && t.textContent === TITLE && $('plDyn'));
  }
  function widen(on) { var m = $('saModal'); var card = m && m.querySelector('.sa-modal-card'); if (card) card.style.width = on ? 'min(900px,96vw)' : ''; }
  (function hookClose() {
    var orig = window.saCloseModal;
    if (typeof orig !== 'function' || orig.__pl) return;
    var f = function () { widen(false); return orig.apply(this, arguments); };
    f.__pl = true; window.saCloseModal = f;
  })();

  function tb(label, fn, tip, extra) {
    return '<button class="sa-tool" style="width:100%;justify-content:center;text-align:center;padding-left:6px;padding-right:6px;white-space:nowrap' + (extra || '') + '" onclick="' + fn + '"' + (tip ? ' data-tip="' + esc(tip) + '"' : '') + '>' + label + '</button>';
  }
  window.plSub = function (fn) { window._saReturn = plOpen; fn(); };
  window.plCreds = function () { plSub(function () { if (typeof window.pxCredentials === 'function') window.pxCredentials(PIPE); }); };
  window.plLogs = function () { plSub(function () { if (typeof window.pxLogs === 'function') window.pxLogs(PIPE); }); };

  function plOpen() {
    window._saReturn = null;
    var d = S.data || {};
    modal(TITLE,
      '<div class="pl-box"><div class="pl-lbl">Client codes (one or many - separate with comma, space or new line)</div>' +
        '<textarea id="plClients" class="pl-in" rows="3" placeholder="9GF02, 9LD150, SN154" style="margin-bottom:10px;font-family:var(--mono)"></textarea>' +
        '<div style="display:grid;grid-template-columns:1fr 1fr 1.4fr;gap:10px;margin-bottom:10px">' +
          '<div><div class="pl-lbl">From date</div><input type="date" id="plFrom" class="pl-in" value="' + iso(1) + '"></div>' +
          '<div><div class="pl-lbl">To date</div><input type="date" id="plTo" class="pl-in" value="' + iso(0) + '"></div>' +
          '<div><div class="pl-lbl">Send the file to</div><input type="text" id="plTo2" class="pl-in" value="' + esc(d.my_email || '') + '" placeholder="your e-mail"></div></div>' +
        '<div style="font-size:11px;color:var(--dim);line-height:1.55;margin-bottom:10px">A row is taken when its <b>trade date</b> OR the <b>date of the file</b> it came from is inside the dates. ' +
        'The Excel file is password protected; nothing is shown here.</div>' +
        '<button class="sa-save" id="plGo" data-no-busy="1" style="width:100%;margin:0" onclick="plSearch()">🔎 Search &amp; e-mail me the file</button></div>' +
      '<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:0 0 8px">' +
        tb('⬇ Fetch today\'s file', 'plFetch()', 'Gets today\'s FNO_CALLING file from the back-office FTP now (it also does this by itself from 10:30).') +
        tb('⬆️ Upload a day', 'plSub(plUpload)', 'Add a FNO_CALLING_<ddmmyyyy>.csv you got by hand.') +
        tb('🔑 Credentials', 'plCreds()', 'The Excel password and the FTP login.') +
        tb('🗂️ Logs', 'plLogs()', 'The log (counts and dates only - no figures).') +
        tb('⚙ Settings', 'plSub(plSettings)', 'Auto fetch on/off, fetch time, WhatsApp alert numbers.') +
      '</div><div id="plMsg"></div><div id="plDyn"><div style="color:var(--muted);font-size:12px">Checking…</div></div>');
    widen(true);
    S.sig = '';
    paintDyn();
    load();
  }
  window.plOpen = plOpen;

  function say(txt, kind) {
    var el = $('plMsg');
    if (el) el.innerHTML = txt ? '<div class="pl-msg" style="color:' + (kind === 'err' ? 'var(--red)' : 'var(--green)') + '">' + esc(txt) + '</div>' : '';
    clearTimeout(S.msgTimer);
    if (txt) S.msgTimer = setTimeout(function () { var e = $('plMsg'); if (e) e.innerHTML = ''; }, 9000);
  }

  // ───────────────────────── render ─────────────────────────
  function kpi(k, v, f) { return '<div class="pl-kpi"><div class="k">' + k + '</div><div class="v">' + v + '</div><div class="f" title="' + esc(f) + '">' + esc(f) + '</div></div>'; }
  function paintDyn(force) {
    var d = S.data, el = $('plDyn');
    if (!el || !d || d.error) { if (el && d && d.error) el.innerHTML = '<div style="color:var(--red)">' + esc(d.error) + '</div>'; return; }
    var sig = JSON.stringify(d);
    if (sig === S.sig && !force) return;
    S.sig = sig;
    var f = d.fetch || {};
    var ban = !d.password_set ? '<div class="pl-ban" style="background:rgba(248,113,113,.10);border:1px solid rgba(248,113,113,.45);color:var(--red)"><b>The Excel password is not set.</b> Nothing can be sent - open <b>Credentials</b> and set it.</div>'
      : d.today_present ? '<div class="pl-ban" style="background:rgba(52,211,153,.08);border:1px solid rgba(52,211,153,.35);color:var(--green)"><b>✓ Today\'s file is stored</b> (' + esc(d.date) + ').</div>'
      : f.gave_up ? '<div class="pl-ban" style="background:rgba(248,113,113,.10);border:1px solid rgba(248,113,113,.45);color:var(--red)"><b>Today\'s file did not come.</b> ' + esc(f.msg || '') + ' Use <b>Fetch today\'s file</b> or <b>Upload a day</b>.</div>'
      : '<div class="pl-ban" style="background:rgba(59,130,246,.08);border:1px solid rgba(59,130,246,.35);color:var(--blue)">' + (d.auto ? '● Auto is ON - today\'s file is fetched from ' + esc(d.fetch_at) + ' (every 5 minutes until it is there).' : 'Auto is OFF - use Fetch today\'s file.') + (f.msg ? ' <span style="color:var(--dim)">Last: ' + esc(f.msg) + '</span>' : '') + '</div>';
    var kp = '<div class="pl-kpis">' +
      kpi('Today\'s file', d.today_present ? '<span style="color:var(--green)">✓ stored</span>' : (d.fetching ? 'fetching…' : '<span style="color:var(--amber)">not yet</span>'), d.fetching ? 'fetching from the FTP' : (f.status || 'waiting for ' + d.fetch_at)) +
      kpi('Days stored', d.days, d.latest ? 'latest ' + d.latest : 'none yet') +
      kpi('Excel password', d.password_set ? '<span style="color:var(--green)">set</span>' : '<span style="color:var(--red)">not set</span>', 'under Credentials') +
      kpi('Search', d.searching ? 'preparing…' : 'ready', 'answer comes by e-mail') + '</div>';
    var rec = (d.recent || []).length ? '<div class="pl-lbl">Latest searches (who asked - no data)</div><div style="margin-bottom:12px">' + d.recent.map(function (r) {
      var c = r.status === 'sent' ? 'var(--green)' : r.status === 'no data' ? 'var(--amber)' : 'var(--red)';
      return '<div class="pl-frow"><span style="width:118px;color:var(--dim)">' + esc(String(r.at || '').slice(5, 16)) + '</span><span style="width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + esc(r.by) + '">' + esc(r.by) + '</span>' +
        '<span class="n">' + esc(r.clients) + ' client(s) · ' + esc(r.from) + ' → ' + esc(r.to_date) + ' · ' + esc(r.rows) + ' row(s)</span><span style="color:' + c + '">' + esc(r.status) + '</span></div>';
    }).join('') + '</div>' : '';
    var files = '<div class="pl-lbl">Stored days (names only)</div><div style="max-height:150px;overflow:auto;margin-bottom:10px">' + ((d.files || []).length ? d.files.map(function (x) {
      return '<div class="pl-frow"><span style="width:18px;color:' + (x.ok ? 'var(--green)' : 'var(--red)') + '">' + (x.ok ? '✓' : '✗') + '</span><span class="n">' + esc(x.name) + '</span><span style="color:var(--dim);font-size:11px">' + kb(x.size) + ' · ' + esc(x.time) + '</span></div>';
    }).join('') : '<div style="color:var(--dim);font-size:12px">No file stored yet.</div>') + '</div>';
    el.innerHTML = ban + kp + rec + files +
      '<div style="font-size:11px;color:var(--dim);line-height:1.6">The stored files cannot be opened or downloaded from the console - they can only be e-mailed (password protected) through a search. Allowed e-mail domain(s): ' + esc((d.allowed_domains || []).join(', ')) + '.</div>';
  }
  function paintTile(d) {
    var chip = $('plChip'), mini = $('plMini');
    if (!chip || !d || d.error) return;
    chip.textContent = d.fetching ? 'fetching' : d.today_present ? 'stored' : !d.auto ? 'auto off' : 'waiting';
    chip.style.color = d.fetching ? 'var(--blue)' : d.today_present ? 'var(--green)' : !d.auto ? 'var(--amber)' : 'var(--dim)';
    mini.textContent = d.today_present ? 'Today stored · ' + d.days + ' days kept' : (d.auto ? 'Fetches from ' + d.fetch_at : 'auto OFF') + ' · ' + d.days + ' days kept';
  }
  function load() {
    var next = 10000;
    return get('/pld/status').then(function (d) {
      S.data = d; paintTile(d); if (modalOpen()) paintDyn(); if (d && (d.fetching || d.searching)) next = 3000;
    }).catch(function () { next = 15000; }).then(function () { schedule(next); });
  }
  function schedule(ms) { clearTimeout(S.timer); S.timer = setTimeout(function () { if (document.hidden) schedule(ms); else load(); }, ms); }
  function reload() { S.sig = ''; clearTimeout(S.timer); setTimeout(load, 700); }

  // ───────────────────────── actions ─────────────────────────
  window.plSearch = function () {
    var btn = $('plGo');
    var body = { clients: $('plClients').value, from_date: $('plFrom').value, to_date: $('plTo').value, to: $('plTo2').value };
    if (btn) { btn.disabled = true; btn.textContent = 'Preparing…'; }
    post('/pld/search', body).then(function (j) {
      if (btn) { btn.disabled = false; btn.innerHTML = '🔎 Search &amp; e-mail me the file'; }
      if (j && j.ok) say('Started - ' + j.clients + ' client(s), ' + j.from + ' to ' + j.to_date + '. The password-protected file will arrive at ' + j.to + ' in a minute.');
      else say((j && (j.error || j.detail)) || 'Could not start.', 'err');
      reload();
    }).catch(function (e) { if (btn) { btn.disabled = false; btn.innerHTML = '🔎 Search &amp; e-mail me the file'; } say('Failed: ' + (e.message || e), 'err'); });
  };
  window.plFetch = function () {
    post('/pld/fetch').then(function (j) { if (j && j.ok) say('Fetch started - watch the status.'); else say((j && (j.error || j.detail)) || 'Could not start.', 'err'); reload(); });
  };

  window.plSettings = function () {
    ask('Settings', function (pw) {
      get('/pld/settings').then(function (s) {
        S.pw = pw;
        modal('⚙ ' + TITLE + ' - settings',
          '<label style="display:flex;gap:8px;align-items:center;font-size:12.5px;margin-bottom:12px"><input type="checkbox" id="plAuto" ' + (s.auto ? 'checked' : '') + '> Fetch the daily file by itself</label>' +
          '<div class="pl-lbl">Fetch from (HH:MM, trading days; tried every 5 minutes until it is there)</div><input type="text" id="plAt" class="pl-in" style="margin-bottom:12px" value="' + esc(s.fetch_at || '10:30') + '">' +
          '<div class="pl-lbl">WhatsApp failure-alert numbers (blank = the common alert numbers of Scheduler &gt; Credentials &gt; WhatsApp)</div><input type="text" id="plAlert" class="pl-in" style="margin-bottom:14px" placeholder="9876543210, 9123456789" value="' + esc(s.alert_numbers || '') + '">' +
          '<button class="sa-save" id="plSetBtn" data-no-busy="1" style="width:100%" onclick="plSetSave()">Save settings</button><div class="sa-msg" id="plSetMsg"></div>');
      });
    });
  };
  window.plSetSave = function () {
    var btn = $('plSetBtn'), m = $('plSetMsg'); if (btn) { btn.disabled = true; btn.textContent = 'Saving…'; }
    post('/pld/settings', { password: S.pw, auto: $('plAuto').checked, fetch_at: $('plAt').value, alert_numbers: $('plAlert').value }).then(function (j) {
      if (btn) { btn.disabled = false; btn.textContent = j && j.ok ? '✓ Saved' : 'Save settings'; }
      if (m) m.innerHTML = j && j.ok ? '<span style="color:var(--green)">Saved.</span>' : '<span style="color:var(--red)">' + esc((j && j.error) || 'Failed') + '</span>';
      reload();
    });
  };

  window.plUpload = function () {
    modal(TITLE + ' - upload a day',
      '<div style="font-size:12.5px;color:var(--muted);line-height:1.6;margin-bottom:12px">Got a day\'s file by hand? Add it here - it is kept in the store under its own name <span style="font-family:var(--mono)">FNO_CALLING_&lt;ddmmyyyy&gt;.csv</span>. Other names are refused.</div>' +
      '<button class="sa-save" data-no-busy="1" style="width:100%" onclick="plUpPick()">📄 Choose files…</button><div id="plUpRes" style="margin-top:12px"></div>');
  };
  window.plUpPick = function () {
    var old = $('plUpInput'); if (old) old.remove();
    var inp = document.createElement('input'); inp.type = 'file'; inp.multiple = true; inp.id = 'plUpInput'; inp.style.display = 'none';
    inp.onchange = function () { var fl = [].slice.call(inp.files); inp.remove(); if (fl.length) plUpSend(fl); };
    document.body.appendChild(inp); inp.click();
  };
  function plUpSend(files) {
    var res = $('plUpRes'); if (res) res.innerHTML = '<div style="color:var(--muted);font-size:12.5px">Uploading ' + files.length + ' file(s)…</div>';
    var fd = new FormData(); files.forEach(function (f) { fd.append('files', f); });
    fetch(API + '/pld/upload', { method: 'POST', body: fd }).then(function (r) { return r.json(); }).then(function (j) {
      if (!res) return;
      if (j.error || j.detail) { res.innerHTML = '<div style="color:var(--red)">' + esc(j.error || j.detail) + '</div>'; return; }
      var h = '<div class="pl-msg" style="color:' + ((j.rejected || []).length ? 'var(--amber)' : 'var(--green)') + '">' + (j.ok || []).length + ' file(s) stored' + ((j.rejected || []).length ? ' · ' + j.rejected.length + ' not accepted' : '') + '</div>';
      (j.ok || []).forEach(function (m) { h += '<div class="pl-frow"><span style="color:var(--green)">✓</span><span class="n">' + esc(m) + '</span></div>'; });
      (j.rejected || []).forEach(function (m) { h += '<div class="pl-frow"><span style="color:var(--red)">✕</span><span class="n">' + esc(m) + '</span></div>'; });
      res.innerHTML = h; reload();
    }).catch(function (e) { if (res) res.innerHTML = '<div style="color:var(--red)">Upload failed: ' + esc(e.message || e) + '</div>'; });
  }

  // ───────────────────────── start ─────────────────────────
  function start() {
    if (build()) load(); else setTimeout(start, 600);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
