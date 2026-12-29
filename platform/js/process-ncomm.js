/* NSE COMM LIMIT FILE - a small card at the END of the Process Center's "Processing & Reports" row (after NCDEX COMM LIMIT).
   Builds NCOMM_DEPOSIT_FILE.txt (core/ncomm_limit.py). Same window and rules as NCDEX COMM LIMIT.
   "Open" shows the window: single downloads (CO collaterals from NSCCL, 3-month active mail file), Credentials, Email To / CC,
   Upload files, Backup files, Logs, Run, Auto on/off, Stop, Settings - plus the KPI cards, the step tiles and the live log.
   The job starts BY ITSELF 10 s after NCDEX COMM LIMIT starts (once a day); Run here is the manual start.
   Backend: /ncomm/* (api.py, core/ncomm_limit.py) and the shared /px/* windows (Credentials, Email, Logs) with pipe=ncomm.
   Injected at serve time (see api.py /legacy); dashboard.html is not modified. */
(function () {
  'use strict';
  if (window.__ncommInjected) return;
  window.__ncommInjected = true;
  var API = (typeof window.API !== 'undefined' && window.API) ? window.API : '';
  var TITLE = 'NSE COMM LIMIT FILE';
  var PIPE = 'ncomm';
  var S = { data: null, sig: '', timer: null, msgTimer: null, bk: null };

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
  function isoToday() { var d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  function isoAgo(n) { var d = new Date(Date.now() - n * 864e5); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }

  var css = document.createElement('style');
  css.textContent =
    '.nm-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:0 0 12px}' +
    '.nm-kpi{border:1px solid var(--line);border-radius:12px;padding:11px 13px;background:var(--panel-2,rgba(255,255,255,.03));min-width:0}' +
    '.nm-kpi .k{font-size:10px;letter-spacing:.6px;text-transform:uppercase;color:var(--dim)}' +
    '.nm-kpi .v{font-size:22px;font-weight:750;margin-top:3px;font-variant-numeric:tabular-nums}' +
    '.nm-kpi .v small{font-size:12px;font-weight:600;color:var(--dim)}' +
    '.nm-kpi .f{font-size:11px;color:var(--muted);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}' +
    '.nm-steps{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:12px}' +
    '@media(max-width:820px){.nm-kpis,.nm-steps{grid-template-columns:repeat(2,1fr)}}' +
    '.nm-step{border:1px solid var(--line);border-radius:11px;padding:9px 11px;background:var(--panel-2);min-width:0}' +
    '.nm-step.ok{border-color:rgba(52,211,153,.4)}.nm-step.failed{border-color:rgba(248,113,113,.55)}.nm-step.running{border-color:var(--amber)}' +
    '.nm-step .n{font-size:12px;font-weight:650}.nm-step .s{font-family:var(--mono);font-size:9.5px;letter-spacing:.7px;text-transform:uppercase;color:var(--dim);margin-top:2px}' +
    '.nm-step.ok .s{color:var(--green)}.nm-step.failed .s{color:var(--red)}.nm-step.running .s{color:var(--amber)}' +
    '.nm-step .m{font-size:10.5px;color:var(--muted);margin-top:3px;line-height:1.35;overflow:hidden;max-height:42px}' +
    '.nm-ban{margin:0 0 12px;padding:10px 12px;border-radius:9px;font-size:12.5px;line-height:1.5}' +
    '.nm-logbox{font-family:var(--mono);font-size:10.5px;line-height:1.65;margin:0 0 12px;padding:9px 12px;border:1px solid var(--line-2);border-radius:9px;background:rgba(255,255,255,.02);max-height:170px;overflow:auto;white-space:pre-wrap;word-break:break-word}' +
    '.nm-msg{font-size:12px;margin:0 0 10px;padding:8px 12px;border-radius:9px;border:1px solid var(--line-2)}' +
    '.nm-lbl{font-size:10.5px;letter-spacing:.5px;text-transform:uppercase;color:var(--dim);margin:0 0 5px}' +
    '.nm-in{background:transparent;border:1px solid var(--line-2);border-radius:8px;color:var(--ink);padding:7px 9px;font-size:12.5px;font-family:inherit}' +
    '.nm-frow{display:flex;gap:8px;align-items:center;padding:4px 0;border-bottom:1px solid var(--line);font-size:12px}' +
    '.nm-frow a{color:var(--blue);text-decoration:none}.nm-frow .n{flex:1;min-width:0;overflow-wrap:anywhere;font-family:var(--mono);font-size:11.5px}' +
    '.nm-chip{padding:4px 11px;border-radius:20px;font-size:11px;font-weight:600;cursor:pointer;border:1px solid var(--line);background:transparent;color:var(--dim)}' +
    '@keyframes nmSpin{to{transform:rotate(360deg)}}.nm-spin{display:inline-block;width:12px;height:12px;box-sizing:border-box;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:nmSpin .8s linear infinite;vertical-align:-2px;margin-right:6px}';
  document.head.appendChild(css);

  // ───────────────────────── the small card (last tile of "Processing & Reports") ─────────────────────────
  function grid() {
    var t = $('task-ms15card') || $('task-mcxcash') || $('task-liveallocation');
    if (t && t.parentNode) return t.parentNode;
    var slot = $('physdelSlot');
    return slot ? slot.parentNode : null;
  }
  function build() {
    if ($('task-ncomm')) return true;
    var g = grid(); if (!g) return false;
    var tile = document.createElement('div');
    tile.className = 'tile'; tile.id = 'task-ncomm';
    tile.style.cssText = '--tile-accent:#38bdf8;cursor:pointer';
    tile.onclick = function () { nmOpen(); };
    tile.innerHTML =
      '<div class="tile-icon">📈</div>' +
      '<div class="tile-name">NSE COMM LIMIT FILE <span class="st" id="nmChip">idle</span></div>' +
      '<div class="tile-desc">Builds the daily NSE commodity limit file (NCOMM_DEPOSIT_FILE.txt), e-mails it and uploads it to Kambala. Starts by itself 10 seconds after NCDEX COMM LIMIT starts.</div>' +
      '<div class="tile-desc" id="nmMini" style="font-family:var(--mono);font-size:10.5px;color:var(--dim)">Checking…</div>' +
      '<div class="tile-actions"><button class="tbtn" style="background:#38bdf8;color:#04202a" onclick="event.stopPropagation();nmOpen()" data-tip="Open NSE COMM LIMIT FILE: downloads, run, auto switch, credentials, e-mail To / CC, upload and backup files, logs.">Open</button></div>';
    g.appendChild(tile);
    return true;
  }
  function keepLast() {      // the last tiles of the row, in this order: MARGIN SHORTAGE, MCX COMM LIMIT, NSE COMM LIMIT FILE
    if (window.__tilesManaged) return;      // process-organizer.js owns the card order (A-Z or your own)
    var els = ['task-ms15card', 'task-mcxcomm', 'task-ncomm'].map(function (i) { return document.getElementById(i); }).filter(Boolean);
    if (!els.length || !els[0].parentNode) return;
    var p = els[0].parentNode; els = els.filter(function (e) { return e.parentNode === p; });
    var kids = [].slice.call(p.children).filter(function (e) { return ['task-mtfconc', 'task-mtforder', 'task-entrisk'].indexOf(e.id) < 0; }), tail = kids.slice(kids.length - els.length);
    if (!els.every(function (e, i) { return tail[i] === e; })) els.forEach(function (e) { p.appendChild(e); });
  }

  function modalOpen() {
    var t = $('saModalTitle'), m = $('saModal');
    return !!(t && m && m.classList.contains('show') && t.textContent === TITLE && $('nmDyn'));
  }
  function widen(on) {
    var m = $('saModal'); var card = m && m.querySelector('.sa-modal-card');
    if (card) card.style.width = on ? 'min(940px,96vw)' : '';
  }
  (function hookClose() {
    var orig = window.saCloseModal;
    if (typeof orig !== 'function' || orig.__nm) return;
    var f = function () { widen(false); return orig.apply(this, arguments); };
    f.__nm = true; window.saCloseModal = f;
  })();

  // ───────────────────────── window ─────────────────────────
  function tb(label, fn, tip, extra) {
    return '<button class="sa-tool" style="width:100%;justify-content:center;text-align:center;padding-left:6px;padding-right:6px;white-space:nowrap' + (extra || '') + '" onclick="' + fn + '"' + (tip ? ' data-tip="' + esc(tip) + '"' : '') + '>' + label + '</button>';
  }
  var RED = ';border-color:rgba(248,113,113,.45);color:var(--red)';
  window.nmSub = function (fn) { window._saReturn = nmOpen; fn(); };
  window.nmCreds = function () { nmSub(function () { if (typeof window.pxCredentials === 'function') window.pxCredentials(PIPE); }); };
  window.nmEmail = function () { nmSub(function () { if (typeof window.pxConfig === 'function') window.pxConfig(PIPE); }); };
  window.nmLogs = function () { nmSub(function () { if (typeof window.pxLogs === 'function') window.pxLogs(PIPE); }); };

  function nmOpen() {
    window._saReturn = null;
    var auto = S.data ? S.data.auto : true;
    modal(TITLE,
      '<div style="display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:0 0 8px">' +
        tb('⬇ CO collaterals (NSCCL)', "nmFetch('co')", 'Gets today\'s CO_ClientLevelCollaterals: copied from CTCL vs NMASS / MCX COMM LIMIT / Margin Shortage when one of them already downloaded it, otherwise downloaded from NMASS (CO file only).') +
        tb('✉ 3-month active mail file', "nmFetch('active')", 'Downloads the previous day\'s NSECOM_3MONTH_ACTIVE_DETAILS (mail "NSE COM 3month active client details") from the mailbox (Monday: Sunday, then Saturday, then Friday).') +
      '</div>' +
      '<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:0 0 8px">' +
        tb('🔑 Credentials', 'nmCreds()', 'NMASS login, mailbox and Kambala FTP.') +
        tb('✉️ Email To / CC', 'nmEmail()', 'Who gets the NSE COMM RMS Limits File mail.') +
        tb('⬆️ Upload files', 'nmSub(nmUpload)', 'Add a file you got by hand to the folder.') +
        tb('📦 Backup files', 'nmSub(nmBackup)', 'Pick a date or a range and download the backed-up files as one zip.') +
        tb('🗂️ Logs', 'nmLogs()', 'The full log of every run.') +
      '</div>' +
      '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:0 0 14px">' +
        tb('▶ Run', 'nmRun()', 'Runs the whole job now. If today\'s run already succeeded it asks for the password; after a failed run it goes straight through.', ';background:var(--blue);color:var(--blue-d);border-color:transparent') +
        tb(auto ? '⏸ Auto: ON' : '▶ Auto: OFF', 'nmAuto()', 'ON: starts by itself 10 s after PROBABLE runs (once a day). OFF: only the Run button starts it. Asks for the password.', auto ? '' : RED) +
        tb('⚙ Settings', 'nmSub(nmSettings)', 'Excluded client codes, start delay, Kambala FTP on/off, WhatsApp alert numbers.') +
        tb('⛔ Stop', 'nmStop()', 'Stops the run or download that is going right now.', RED) +
      '</div><div id="nmMsg"></div><div id="nmDyn"><div style="color:var(--muted);font-size:12px">Checking…</div></div>');
    widen(true);
    S.sig = '';
    paintDyn();
    load();
  }
  window.nmOpen = nmOpen;

  function say(txt, kind) {
    var el = $('nmMsg');
    if (el) el.innerHTML = txt ? '<div class="nm-msg" style="color:' + (kind === 'err' ? 'var(--red)' : 'var(--green)') + '">' + esc(txt) + '</div>' : '';
    clearTimeout(S.msgTimer);
    if (txt) S.msgTimer = setTimeout(function () { var e = $('nmMsg'); if (e) e.innerHTML = ''; }, 8000);
  }

  // ───────────────────────── render ─────────────────────────
  var ST = { idle: 'Not run yet today', running: 'Running…', done: '✓ Done', failed: '✗ Failed', stopped: 'Stopped' };
  function kpi(k, v, f) { return '<div class="nm-kpi"><div class="k">' + k + '</div><div class="v">' + v + '</div><div class="f" title="' + esc(f) + '">' + esc(f) + '</div></div>'; }
  function banner(d) {
    if (d.status === 'failed') return '<div class="nm-ban" style="background:rgba(248,113,113,.10);border:1px solid rgba(248,113,113,.45);color:var(--red)"><b>Today\'s run FAILED.</b> ' + esc(d.error || '') + ' <span style="color:var(--dim)">· ' + (d.alert_sent ? 'WhatsApp alert sent' : 'alert not sent' + (d.alert_reason ? ' (' + esc(d.alert_reason) + ')' : '')) + ' · press <b>Run</b> to try again (no password needed).</span></div>';
    if (d.status === 'done') return '<div class="nm-ban" style="background:rgba(52,211,153,.08);border:1px solid rgba(52,211,153,.35);color:var(--green)"><b>✓ Done today</b> - ' + esc(d.rows) + ' clients written · mail sent' + (d.uploaded ? ' · uploaded to Kambala' : ' · <span style="color:var(--amber)">NOT uploaded to Kambala</span>') + ' · Run again asks for the password.</div>';
    if (!d.auto) return '<div class="nm-ban" style="background:rgba(251,191,36,.10);border:1px solid rgba(251,191,36,.45);color:var(--amber)"><b>Auto is OFF</b> - it will not start with PROBABLE. Use Run.</div>';
    return '<div class="nm-ban" style="background:rgba(59,130,246,.08);border:1px solid rgba(59,130,246,.35);color:var(--blue)">' + (d.auto_tried ? 'The automatic start has already happened today.' : '● Auto is ON - starts ' + esc((d.settings || {}).delay_s) + ' s after Run is clicked on PROBABLE (once a day).') + '</div>';
  }
  function kpis(d) {
    var ins = d.inputs || [], ok = ins.filter(function (x) { return x.ok; }).length;
    var run = d.running ? 'Running' : (ST[d.status] || d.status);
    return '<div class="nm-kpis">' +
      kpi('Today', '<span style="color:' + (d.status === 'failed' ? 'var(--red)' : d.status === 'done' ? 'var(--green)' : 'var(--ink)') + '">' + run + '</span>', (d.started ? 'started ' + d.started.slice(11, 16) : 'not started') + (d.trigger ? ' · ' + d.trigger : '') + (d.by ? ' · ' + d.by : '')) +
      kpi('Input files', ok + '<small> / ' + ins.length + '</small>', ok === ins.length ? 'all of today\'s files are in the folder' : 'missing: ' + ins.filter(function (x) { return !x.ok; }).map(function (x) { return x.label; }).join(', ')) +
      kpi('Clients written', d.rows == null ? '—' : d.rows, d.rows == null ? 'file not built yet' : (d.with_collateral || 0) + ' with collateral · ' + (d.added || 0) + ' added from the 3-month file') +
      kpi('Mail · Kambala', (d.mailed ? '✓' : '—') + ' · ' + (d.uploaded ? '✓' : '—'), 'e-mail sent · FTP upload') + '</div>';
  }
  function steps(d) {
    return '<div class="nm-lbl">Steps</div><div class="nm-steps">' + (d.steps || []).map(function (s) {
      var c = s.status === 'ok' || s.status === 'skipped' ? 'ok' : s.status === 'failed' ? 'failed' : s.status === 'running' ? 'running' : '';
      var t = { ok: '✓ done', skipped: '✓ already there', failed: '✗ failed', running: 'running…', stopped: 'stopped' }[s.status] || '—';
      return '<div class="nm-step ' + c + '"><div class="n">' + esc(s.label) + '</div><div class="s">' + t + '</div><div class="m" title="' + esc(s.msg) + '">' + esc(s.msg) + '</div></div>';
    }).join('') + '</div>';
  }
  function inputs(d) {
    return '<div class="nm-lbl">Files in the folder</div><div style="margin-bottom:12px">' + (d.inputs || []).map(function (x) {
      return '<div class="nm-frow"><span style="width:18px;color:' + (x.ok ? 'var(--green)' : 'var(--red)') + '">' + (x.ok ? '✓' : '✗') + '</span><span style="width:170px;color:var(--muted)">' + esc(x.label) + '</span><span class="n">' + (x.found ? esc(x.name) : '— not there') + '</span>' +
        '<span style="color:var(--dim);font-size:11px">' + (x.found ? kb(x.size) + ' · ' + esc(x.time) + (x.ok ? '' : ' · ' + esc(x.why)) : '') + '</span></div>';
    }).join('') + '</div>';
  }
  function logBox(d) {
    var lines = d.log || [];
    return '<div class="nm-lbl">Live log</div><div class="nm-logbox" id="nmLogBox">' + (lines.length ? lines.slice(-30).map(esc).join('\n') : 'No activity since the server started. The full log of every run is under 🗂️ Logs.') + '</div>';
  }
  function paintDyn(force) {
    var d = S.data, el = $('nmDyn');
    if (!el || !d || !d.steps) return;
    var sig = JSON.stringify(d);
    if (sig === S.sig && !force) return;
    S.sig = sig;
    var old = $('nmLogBox'), stick = !old || (old.scrollHeight - old.scrollTop - old.clientHeight < 30), keep = old ? old.scrollTop : 0;
    el.innerHTML = banner(d) + kpis(d) + steps(d) + logBox(d) + inputs(d) +
      '<div style="font-size:11px;color:var(--dim);line-height:1.6">Folder: <span style="font-family:var(--mono)">' + esc(d.folder) + '</span> · backups in <span style="font-family:var(--mono)">BACKUPFILES AUTOMATED / dd-mm-yyyy</span>. ' +
      'Files already in the folder are never downloaded again. The CO file is copied from CTCL vs NMASS / MCX COMM LIMIT / Margin Shortage when one of them already downloaded it today, so NMASS is not logged in to twice.</div>';
    var nb = $('nmLogBox'); if (nb) nb.scrollTop = stick ? nb.scrollHeight : keep;
  }
  function paintTile(d) {
    var chip = $('nmChip'), mini = $('nmMini');
    if (!chip || !d || !d.steps) return;
    chip.textContent = d.running ? 'running' : d.status === 'failed' ? 'failed' : d.status === 'done' ? 'done' : !d.auto ? 'auto off' : 'idle';
    chip.style.color = d.running ? 'var(--blue)' : d.status === 'failed' ? 'var(--red)' : d.status === 'done' ? 'var(--green)' : !d.auto ? 'var(--amber)' : 'var(--dim)';
    var ok = (d.inputs || []).filter(function (x) { return x.ok; }).length;
    mini.textContent = d.running ? 'Running…' : d.status === 'done' ? 'Done · ' + d.rows + ' clients' + (d.uploaded ? ' · uploaded' : '') : d.status === 'failed' ? 'Failed - open for details' : ok + ' / ' + (d.inputs || []).length + ' files in' + (d.auto ? ' · waits for PROBABLE' : ' · auto OFF');
  }
  function load() {
    var next = 8000;
    return get('/ncomm/status').then(function (d) {
      S.data = d;
      if (d && d.steps) { paintTile(d); if (modalOpen()) paintDyn(); if (d.running || d.fetching) next = 2500; }
    }).catch(function () { next = 15000; }).then(function () { schedule(next); });
  }
  function schedule(ms) {
    clearTimeout(S.timer);
    S.timer = setTimeout(function () { if (document.hidden) { schedule(ms); } else { load(); } }, ms);
  }
  function reload() { S.sig = ''; clearTimeout(S.timer); setTimeout(load, 700); }

  // ───────────────────────── actions ─────────────────────────
  window.nmFetch = function (what) {
    post('/ncomm/fetch', { what: what }).then(function (j) {
      if (j && j.ok) say('Download started - watch the live log.'); else say((j && (j.error || j.detail)) || 'Could not start.', 'err');
      reload();
    });
  };
  function startRun(pw) {
    post('/ncomm/run', pw ? { password: pw } : {}).then(function (j) {
      if (j && j.need_password) { ask('Run again (today\'s run already succeeded)', function (p) { startRun(p); }); return; }
      if (j && j.ok) say('Started - watch the steps and the live log.'); else say((j && (j.error || j.msg || j.detail)) || 'Could not start.', 'err');
      reload();
    });
  }
  window.nmRun = function () { startRun(''); };
  window.nmStop = function () {
    if (!window.confirm('Stop the run / download that is going now?')) return;
    post('/ncomm/stop').then(function (j) { say(j && j.stopped ? 'Stopping…' : 'Nothing is running.'); reload(); });
  };
  window.nmAuto = function () {
    var on = !(S.data && S.data.auto);
    ask(on ? 'Switch auto start ON' : 'Switch auto start OFF', function (pw) {
      post('/ncomm/settings', { password: pw, auto: on }).then(function (j) {
        nmOpen();
        if (j && j.ok) say(on ? 'Auto is ON - starts 10 s after PROBABLE runs.' : 'Auto is OFF - only the Run button starts it.'); else say((j && j.error) || 'Failed', 'err');
        reload();
      });
    });
  };

  // ───────────────────────── Settings ─────────────────────────
  window.nmSettings = function () {
    ask('Settings', function (pw) {
      get('/ncomm/settings').then(function (s) {
        S.pw = pw;
        modal('⚙ ' + TITLE + ' - settings',
          '<div class="nm-lbl">Client codes always left out (comma separated)</div><input type="text" id="nmExcl" class="nm-in" style="width:100%;margin-bottom:12px" value="' + esc(s.excluded || '') + '">' +
          '<div class="nm-lbl">Start delay after PROBABLE Run (seconds)</div><input type="number" id="nmDelay" min="0" max="600" class="nm-in" style="width:100%;margin-bottom:12px" value="' + esc(s.delay_s) + '">' +
          '<label style="display:flex;gap:8px;align-items:center;font-size:12.5px;margin-bottom:12px"><input type="checkbox" id="nmFtp" ' + (s.ftp_enabled ? 'checked' : '') + '> Upload the finished file to Kambala FTP</label>' +
          '<div class="nm-lbl">WhatsApp failure-alert numbers (blank = the common alert numbers of Scheduler &gt; Credentials &gt; WhatsApp)</div><input type="text" id="nmAlert" class="nm-in" style="width:100%;margin-bottom:14px" placeholder="9876543210, 9123456789" value="' + esc(s.alert_numbers || '') + '">' +
          '<button class="sa-save" id="nmSetBtn" data-no-busy="1" style="width:100%" onclick="nmSetSave()">Save settings</button><div class="sa-msg" id="nmSetMsg"></div>');
      });
    });
  };
  window.nmSetSave = function () {
    var btn = $('nmSetBtn'), m = $('nmSetMsg'); if (btn) { btn.disabled = true; btn.textContent = 'Saving…'; }
    post('/ncomm/settings', { password: S.pw, excluded: $('nmExcl').value, delay_s: parseInt($('nmDelay').value || '10', 10), ftp_enabled: $('nmFtp').checked, alert_numbers: $('nmAlert').value }).then(function (j) {
      if (btn) { btn.disabled = false; btn.textContent = j && j.ok ? '✓ Saved' : 'Save settings'; }
      if (m) m.innerHTML = j && j.ok ? '<span style="color:var(--green)">Saved.</span>' : '<span style="color:var(--red)">' + esc((j && j.error) || 'Failed') + '</span>';
      reload();
    });
  };

  // ───────────────────────── Backup files ─────────────────────────
  window.nmBackup = function () {
    var t = isoToday();
    S.bk = { from: isoAgo(0), to: t, data: null };
    modal('📦 ' + TITLE + ' - backup files',
      '<div style="font-size:12.5px;color:var(--muted);line-height:1.55;margin-bottom:12px">After every successful run the day\'s input files and the finished limit file are kept in <span style="font-family:var(--mono)">BACKUPFILES AUTOMATED / dd-mm-yyyy</span>. Pick one day or a range.</div>' +
      '<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:10px"><div><div class="nm-lbl">From</div><input type="date" id="nmBkFrom" class="nm-in" style="width:100%" value="' + S.bk.from + '" onchange="nmBkLoad()"></div>' +
      '<div><div class="nm-lbl">To</div><input type="date" id="nmBkTo" class="nm-in" style="width:100%" value="' + S.bk.to + '" onchange="nmBkLoad()"></div></div>' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px"><button class="nm-chip" onclick="nmBkQuick(0)">Today</button><button class="nm-chip" onclick="nmBkQuick(1)">Yesterday</button><button class="nm-chip" onclick="nmBkQuick(7)">Last 7 days</button><button class="nm-chip" onclick="nmBkQuick(30)">Last 30 days</button></div>' +
      '<div id="nmBkList" style="margin-bottom:12px"><div style="color:var(--muted);font-size:12px">Loading…</div></div>' +
      '<button class="sa-save" id="nmBkGo" data-no-busy="1" style="width:100%" onclick="nmBkDownload()">⬇ Download zip</button>');
    widen(true);
    nmBkLoad();
  };
  window.nmBkQuick = function (n) { $('nmBkTo').value = n === 1 ? isoAgo(1) : isoToday(); $('nmBkFrom').value = isoAgo(n); nmBkLoad(); };
  window.nmBkLoad = function () {
    var a = $('nmBkFrom').value, b = $('nmBkTo').value || a; if (b < a) { var x = a; a = b; b = x; }
    S.bk.from = a; S.bk.to = b;
    get('/ncomm/range?from_date=' + encodeURIComponent(a) + '&to_date=' + encodeURIComponent(b)).then(function (j) {
      var l = $('nmBkList'); if (!l) return;
      var byDay = {}; (j.files || []).forEach(function (f) { (byDay[f.date] = byDay[f.date] || []).push(f); });
      var days = Object.keys(byDay), tot = (j.files || []).length;
      l.innerHTML = tot ? days.map(function (day) {
        return '<details style="border:1px solid var(--line);border-radius:10px;padding:8px 12px;margin-bottom:8px"' + (days.length === 1 ? ' open' : '') + '><summary style="cursor:pointer;font-size:13px;font-weight:650">' + esc(day) + ' <span style="font-weight:400;color:var(--dim)">· ' + byDay[day].length + ' files</span></summary>' +
          byDay[day].map(function (f) { return '<div class="nm-frow"><span class="n">' + esc(f.name) + '</span><span style="color:var(--dim);font-size:11px">' + kb(f.size) + '</span><a href="' + API + '/ncomm/file?date=' + encodeURIComponent(day) + '&name=' + encodeURIComponent(f.name) + '" download>⬇</a></div>'; }).join('') + '</details>';
      }).join('') : '<div style="color:var(--dim);font-size:13px;padding:8px 0">No backed-up files for that ' + (a === b ? 'day' : 'range') + '.</div>';
      var go = $('nmBkGo'); if (go) { go.disabled = !tot; go.style.opacity = tot ? '1' : '.45'; }
    });
  };
  window.nmBkDownload = function () { window.location.href = API + '/ncomm/zip-range?from_date=' + encodeURIComponent(S.bk.from) + '&to_date=' + encodeURIComponent(S.bk.to); };

  // ───────────────────────── Upload files ─────────────────────────
  window.nmUpload = function () {
    modal('⬆️ ' + TITLE + ' - upload files',
      '<div style="font-size:12.5px;color:var(--muted);line-height:1.6;margin-bottom:12px">Got a file by hand? Add it here - it goes into the working folder under its own name and the next run uses it instead of downloading.</div>' +
      '<div style="padding:10px 14px;border:1px dashed var(--line-2);border-radius:10px;font-size:11.5px;line-height:1.9;margin-bottom:12px"><b style="font-size:10.5px;letter-spacing:.5px;text-transform:uppercase">Files used</b><br><span style="font-family:var(--mono);color:var(--teal)">CO_ClientLevelCollaterals_&lt;ddmmyyyy&gt;&lt;hhmmss&gt;.csv (today)<br>NSECOM_3MONTH_ACTIVE_DETAILS_&lt;ddmmyyyy&gt;.csv (previous day)</span></div>' +
      '<button class="sa-save" data-no-busy="1" style="width:100%" onclick="nmUpPick()">📄 Choose files…</button><div id="nmUpRes" style="margin-top:12px"></div>');
  };
  window.nmUpPick = function () {
    var old = $('nmUpInput'); if (old) old.remove();
    var inp = document.createElement('input'); inp.type = 'file'; inp.multiple = true; inp.id = 'nmUpInput'; inp.style.display = 'none';
    inp.onchange = function () { var fl = [].slice.call(inp.files); inp.remove(); if (fl.length) nmUpSend(fl); };
    document.body.appendChild(inp); inp.click();
  };
  function nmUpSend(files) {
    var res = $('nmUpRes'); if (res) res.innerHTML = '<div style="color:var(--muted);font-size:12.5px"><span class="nm-spin"></span>Uploading ' + files.length + ' file(s)…</div>';
    var fd = new FormData(); files.forEach(function (f) { fd.append('files', f); });
    fetch(API + '/ncomm/upload', { method: 'POST', body: fd }).then(function (r) { return r.json(); }).then(function (j) {
      if (!res) return;
      if (j.error || j.detail) { res.innerHTML = '<div style="color:var(--red)">' + esc(j.error || j.detail) + '</div>'; return; }
      var h = '<div class="nm-msg" style="color:' + ((j.rejected || []).length ? 'var(--amber)' : 'var(--green)') + '">' + (j.ok || []).length + ' file(s) saved' + ((j.rejected || []).length ? ' · ' + j.rejected.length + ' not accepted' : '') + '</div>';
      (j.ok || []).forEach(function (m) { h += '<div class="nm-frow"><span style="color:var(--green)">✓</span><span class="n">' + esc(m) + '</span></div>'; });
      (j.rejected || []).forEach(function (m) { h += '<div class="nm-frow"><span style="color:var(--red)">✕</span><span class="n">' + esc(m) + '</span></div>'; });
      res.innerHTML = h; reload();
    }).catch(function (e) { if (res) res.innerHTML = '<div style="color:var(--red)">Upload failed: ' + esc(e.message || e) + '</div>'; });
  }

  // ───────────────────────── start ─────────────────────────
  function start() {
    if (build()) {
      load();
      var n = 0, iv = setInterval(function () { keepLast(); if (++n > 24) clearInterval(iv); }, 1500);
    } else setTimeout(start, 600);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
