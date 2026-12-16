/* ENTERPRISE RISK REPORT > "Data file" window - the daily DATA_FILE_<ddmmyyyy>.csv kept on the console server.
   Import: one file a day, several files, or a whole folder from your PC (sub-folders are scanned; the browser sends each
   DATA_FILE_*.csv to the server). Export: any day, or a date range as one zip (csv or xlsx). Delete a day: console password.
   Stand-alone - the Enterprise Risk run does not read this. Backend: /entrisk-data/* (api.py, core/er_datafile.py).
   Opened by the "Data file" button of the ENTERPRISE RISK REPORT window (process-entrisk.js calls window.entDataOpen). */
(function () {
  'use strict';
  if (window.__entDataInjected) return;
  window.__entDataInjected = true;
  var API = (typeof window.API !== 'undefined' && window.API) ? window.API : '';
  var TITLE = 'ENTERPRISE RISK REPORT';
  var BASE = '/entrisk-data';
  var NAME_RX = /^DATA[_\- ]?FILE[_\- ]*(?:(\d{2})[-_.]?(\d{2})[-_.]?(\d{4})|(\d{4})[-_.](\d{2})[-_.]\d{2})(?!\d).*\.csv$/i;
  var NAME_RX2 = /^DATA[_\- ]?FILE[_\- ]*(?:(\d{2})[-_.]?(\d{2})[-_.]?(\d{4})|(\d{4})[-_.](\d{2})[-_.](\d{2}))(?!\d)/i;
  function dateOf(name) {                       // -> 'yyyy-mm-dd' or ''
    var m = NAME_RX2.exec(name); if (!m || !/\.csv$/i.test(name)) return '';
    var y, mo, d;
    if (m[1]) { d = +m[1]; mo = +m[2]; y = +m[3]; } else { y = +m[4]; mo = +m[5]; d = +m[6]; }
    var t = new Date(y, mo - 1, d); if (isNaN(t) || t.getMonth() !== mo - 1 || t.getDate() !== d) return '';
    return y + '-' + String(mo).padStart(2, '0') + '-' + String(d).padStart(2, '0');
  }
  function dateOrder() {                        // the order your browser shows in the date boxes, e.g. "MM/DD/YYYY"
    try {
      return new Intl.DateTimeFormat(undefined, { year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date(2026, 11, 25))
        .map(function (p) { return p.type === 'month' ? 'MM' : p.type === 'day' ? 'DD' : p.type === 'year' ? 'YYYY' : p.value; }).join('');
    } catch (e) { return 'MM/DD/YYYY'; }
  }
  var S = { st: null, list: [], staged: [], busy: false, month: '', from: '', to: '', fmt: 'csv' };

  function esc(s) { return String(s == null ? '' : s).replace(/[<>&"']/g, function (c) { return { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function $(id) { return document.getElementById(id); }
  function kb(n) { n = Number(n || 0); return n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
  function num(n) { return Number(n || 0).toLocaleString('en-IN'); }
  function iso(n) { var d = new Date(Date.now() - (n || 0) * 864e5); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  function get(path) { return fetch(API + path, { cache: 'no-store' }).then(function (r) { return r.json(); }); }
  function post(path, body) {
    return fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { j._status = r.status; return j; }); });
  }
  function ask(what, cb) { if (typeof window.saAskPassword === 'function') window.saAskPassword(what, cb); }
  function modal(t, h) { var tip = $('globalTip'); if (tip) tip.style.display = 'none'; if (typeof window.saShowModal === 'function') window.saShowModal(t, h); }
  function open_() { var t = $('saModalTitle'), m = $('saModal'); return !!(t && m && m.classList.contains('show') && t.textContent.indexOf('data file') >= 0 && $('edfDyn')); }
  function toast(text, kind) {
    var old = $('edfToast'); if (old) old.remove();
    var el = document.createElement('div'); el.id = 'edfToast';
    var col = kind === 'err' ? 'var(--red,#f87171)' : kind === 'warn' ? 'var(--amber,#fbbf24)' : 'var(--green,#34d399)';
    el.style.cssText = 'position:fixed;top:22px;left:50%;transform:translateX(-50%);z-index:100000;max-width:min(560px,92vw);padding:12px 18px;border-radius:12px;' +
      'background:var(--panel,#141821);color:var(--ink,#e8ecf3);border:1px solid ' + col + ';box-shadow:0 10px 34px rgba(0,0,0,.5);font-size:13px;line-height:1.45';
    el.textContent = text;
    document.body.appendChild(el);
    setTimeout(function () { if (el.parentNode) el.remove(); }, kind === 'err' ? 7000 : 3800);
  }
  function confirmBox(title, text, okLabel, cb) {
    var old = $('edfConfirm'); if (old) old.remove();
    var bg = document.createElement('div'); bg.id = 'edfConfirm';
    bg.style.cssText = 'position:fixed;inset:0;z-index:100001;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center';
    bg.innerHTML = '<div style="background:var(--panel,#141821);color:var(--ink,#e8ecf3);border:1px solid var(--line-2,#2a3342);border-radius:14px;padding:20px 22px;width:min(420px,92vw);box-shadow:0 20px 60px rgba(0,0,0,.6)">' +
      '<div style="font-size:15px;font-weight:700;margin-bottom:8px">' + esc(title) + '</div><div style="font-size:13px;color:var(--muted,#9aa4b5);line-height:1.5;margin-bottom:16px">' + esc(text) + '</div>' +
      '<div style="display:flex;gap:10px;justify-content:flex-end"><button class="sa-tool" id="edfNo" style="min-width:90px">Cancel</button><button class="sa-tool" id="edfYes" style="min-width:90px;background:var(--red,#f87171);color:#2a0a0a;border-color:transparent">' + esc(okLabel || 'OK') + '</button></div></div>';
    document.body.appendChild(bg);
    $('edfNo').onclick = function () { bg.remove(); };
    $('edfYes').onclick = function () { bg.remove(); cb(); };
    bg.onclick = function (e) { if (e.target === bg) bg.remove(); };
  }

  var css = document.createElement('style');
  css.textContent =
    '.edf-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:0 0 12px}' +
    '@media(max-width:820px){.edf-kpis{grid-template-columns:repeat(2,1fr)}}' +
    '.edf-box{border:1px solid var(--line);border-radius:12px;padding:14px;margin:0 0 12px;background:var(--panel-2,rgba(255,255,255,.03))}' +
    '.edf-box h4{margin:0 0 4px;font-size:13.5px;font-weight:700}' +
    '.edf-sub{font-size:12px;color:var(--muted);line-height:1.55;margin:0 0 10px}' +
    '.edf-dz{border:1.5px dashed var(--line-2);border-radius:10px;padding:14px;text-align:center;font-size:12.5px;color:var(--muted)}' +
    '.edf-dz.over{border-color:var(--blue);background:rgba(59,130,246,.07)}' +
    '.edf-tag{display:inline-block;font-size:10.5px;padding:1px 7px;border-radius:6px;font-weight:650}' +
    '.edf-ok{background:rgba(52,211,153,.14);color:var(--green)}.edf-warn{background:rgba(251,191,36,.14);color:var(--amber)}' +
    '.edf-bad{background:rgba(248,113,113,.14);color:var(--red)}.edf-dim{background:rgba(255,255,255,.06);color:var(--dim)}' +
    '.edf-tbl{width:100%;border-collapse:collapse;font-size:12px}.edf-tbl th{font-weight:500;color:var(--dim);text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--panel,#141821)}' +
    '.edf-tbl td{padding:5px 8px;border-bottom:1px solid var(--line)}.edf-tbl a{color:var(--blue);text-decoration:none;margin-right:10px;cursor:pointer}.edf-tbl a.del{color:var(--red)}' +
    '.edf-scroll{max-height:260px;overflow:auto;border:1px solid var(--line);border-radius:9px}';
  document.head.appendChild(css);

  function widen() { var m = $('saModal'); var card = m && m.querySelector('.sa-modal-card'); if (card) card.style.width = 'min(940px,96vw)'; }

  // ───────────────────────── window ─────────────────────────
  function entDataOpen() {
    S.staged = []; S.busy = false; S.from = S.from || iso(30); S.to = S.to || iso(0);
    modal(TITLE + ' - data file',
      '<div class="edf-sub">The daily <span style="font-family:var(--mono)">DATA_FILE_ddmmyyyy.csv</span> (every listed company) is kept here on the server, one file per day. ' +
        'Import it every day, or import several days / a whole folder when some were missed. The date is read from the file name in <b>DDMMYYYY</b> form (DATA_FILE_15122026.csv = 15-12-2026). Anything stored can be exported again.</div>' +
      '<div id="edfKpis"></div>' +
      '<div class="edf-box"><h4>⬆ Import data file</h4>' +
        '<div class="edf-sub">Daily: choose the one file. Missed days: choose several files, or <b>Import folder</b> - the folder and all its sub-folders are scanned and only <span style="font-family:var(--mono)">DATA_FILE_*.csv</span> files are taken. ' +
        'Your files are only read; they are saved on the server, not changed or deleted on your PC.</div>' +
        '<div class="edf-dz" id="edfDz">' +
          '<button class="sa-tool" data-no-busy="1" onclick="edfPick(false)" style="margin-right:8px">📄 Import file(s)…</button>' +
          '<button class="sa-tool" data-no-busy="1" onclick="edfPick(true)">📁 Import folder…</button>' +
          '<div style="margin-top:8px">or drop the files here</div></div>' +
        '<div id="edfStage"></div></div>' +
      '<div class="edf-box"><h4>⬇ Export / backup</h4>' +
        '<div class="edf-sub">Pick a date range and download every stored day in it as one zip (the original CSVs, or Excel files).</div>' +
        '<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-bottom:8px">' +
          '<div><div class="ent-lbl">From</div><input type="date" id="edfFrom" class="ent-in" style="width:100%" value="' + S.from + '" onchange="edfRange()"></div>' +
          '<div><div class="ent-lbl">To</div><input type="date" id="edfTo" class="ent-in" style="width:100%" value="' + S.to + '" onchange="edfRange()"></div>' +
          '<div><div class="ent-lbl">Format</div><select id="edfFmt" class="ent-in" style="width:100%"><option value="csv">CSV (original)</option><option value="xlsx">Excel (.xlsx)</option></select></div></div>' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">' +
          '<button class="ent-chip" onclick="edfQuick(0)">Today</button><button class="ent-chip" onclick="edfQuick(7)">Last 7 days</button>' +
          '<button class="ent-chip" onclick="edfQuick(30)">Last 30 days</button><button class="ent-chip" onclick="edfQuick(90)">Last 90 days</button><button class="ent-chip" onclick="edfQuick(-1)">Everything</button></div>' +
        '<div class="edf-sub" style="margin:-4px 0 8px">Date boxes follow your browser: <b>' + dateOrder() + '</b>. The file names use <b>DDMMYYYY</b> (15 December 2026 = 15122026).</div>' +
        '<div id="edfRangeInfo" class="edf-sub"></div>' +
        '<button class="sa-save" id="edfZip" data-no-busy="1" style="width:100%" onclick="edfZip()">⬇ Download zip</button></div>' +
      '<div class="edf-box"><h4>Stored files</h4><div style="display:flex;gap:10px;align-items:center;margin:6px 0 8px"><span class="ent-lbl" style="margin:0">Month</span>' +
        '<select id="edfMonth" class="ent-in" onchange="edfMonth(this.value)"></select></div>' +
        '<div class="edf-scroll"><table class="edf-tbl"><thead><tr><th>Date</th><th>Day</th><th>Rows</th><th>Size</th><th>Imported</th><th>Download</th></tr></thead><tbody id="edfRows"></tbody></table></div></div>' +
      '<div id="edfDyn"></div>');
    widen();
    bindDrop();
    load();
  }
  window.entDataOpen = entDataOpen;

  function load() {
    Promise.all([get(BASE + '/status'), get(BASE + '/list')]).then(function (r) {
      S.st = r[0]; S.list = (r[1] && r[1].files) || [];
      paintKpis(); paintList(); rangeInfo();
    }).catch(function () { var k = $('edfKpis'); if (k) k.innerHTML = '<div class="ent-msg" style="color:var(--red)">Could not read the data file list.</div>'; });
  }

  function kpi(k, v, f) { return '<div class="ent-kpi"><div class="k">' + k + '</div><div class="v">' + v + '</div><div class="f" title="' + esc(f) + '">' + esc(f) + '</div></div>'; }
  function dmy(i) { return i ? i.slice(8, 10) + '-' + i.slice(5, 7) + '-' + i.slice(0, 4) : '—'; }
  function paintKpis() {
    var s = S.st || {}, el = $('edfKpis'); if (!el) return;
    el.innerHTML = '<div class="edf-kpis">' +
      kpi('Latest stored', s.latest ? dmy(s.latest) : '—', s.latest_at ? ('imported ' + String(s.latest_at).replace('T', ' ') + (s.latest_by ? ' by ' + s.latest_by : '')) : 'nothing imported yet') +
      kpi('Days stored', num(s.count), s.first ? ('from ' + dmy(s.first)) : '') +
      kpi('Today\'s file', s.today_in ? '<span style="color:var(--green)">In place</span>' : '<span style="color:var(--amber)">Not yet</span>', s.today_in ? 'imported' : 'import it after you download it') +
      kpi('Rows (latest)', num(s.latest_rows), 'companies in the latest file') + '</div>' +
      ((s.missing || []).length ? '<div class="edf-sub" style="margin:-4px 0 10px">Trading days (last 30 days) with no file: <span style="font-family:var(--mono)">' + esc(s.missing.slice(0, 12).join(', ')) + (s.missing.length > 12 ? ' …' : '') + '</span></div>' : '');
  }

  function paintList() {
    var sel = $('edfMonth'), body = $('edfRows'); if (!sel || !body) return;
    var months = []; S.list.forEach(function (f) { if (months.indexOf(f.month) < 0) months.push(f.month); });
    if (!S.month || (S.month !== 'ALL' && months.indexOf(S.month) < 0)) S.month = months[0] || 'ALL';
    sel.innerHTML = '<option value="ALL"' + (S.month === 'ALL' ? ' selected' : '') + '>All months</option>' + months.map(function (m) { return '<option value="' + m + '"' + (S.month === m ? ' selected' : '') + '>' + m.replace('_', ' ') + '</option>'; }).join('');
    var rows = S.list.filter(function (f) { return S.month === 'ALL' || f.month === S.month; });
    body.innerHTML = rows.length ? rows.map(function (f) {
      return '<tr><td>' + esc(f.date_text) + '</td><td>' + esc(f.day) + '</td><td>' + num(f.rows) + '</td><td>' + kb(f.bytes) + '</td><td style="color:var(--dim)">' + esc(String(f.imported_at || '').replace('T', ' ').slice(0, 16)) + (f.by ? ' · ' + esc(f.by) : '') + '</td>' +
        '<td><a href="' + API + BASE + '/file?date=' + f.date + '" download>CSV</a><a href="' + API + BASE + '/xlsx?date=' + f.date + '" download>Excel</a><a class="del" onclick="edfDelete(\'' + f.date + '\')">Delete</a></td></tr>';
    }).join('') : '<tr><td colspan="6" style="color:var(--dim);padding:12px">No file stored yet.</td></tr>';
  }
  window.edfMonth = function (m) { S.month = m; paintList(); };

  // ───────────────────────── export ─────────────────────────
  function rangeInfo() {
    var el = $('edfRangeInfo'); if (!el) return;
    var a = $('edfFrom').value, b = $('edfTo').value || a; if (b < a) { var x = a; a = b; b = x; }
    var n = S.list.filter(function (f) { return f.date >= a && f.date <= b; }).length;
    el.innerHTML = n ? '<b>' + n + '</b> stored day(s) between ' + dmy(a) + ' and ' + dmy(b) + '.' : 'No stored day between ' + dmy(a) + ' and ' + dmy(b) + '.';
    var z = $('edfZip'); if (z) { z.disabled = !n; z.style.opacity = n ? '1' : '.45'; }
  }
  window.edfRange = function () { S.from = $('edfFrom').value; S.to = $('edfTo').value; rangeInfo(); };
  window.edfQuick = function (n) {
    if (n < 0) { $('edfFrom').value = (S.st && S.st.first) || iso(365); $('edfTo').value = iso(0); } else { $('edfFrom').value = iso(n); $('edfTo').value = iso(0); }
    edfRange();
  };
  window.edfZip = function () {
    var a = $('edfFrom').value, b = $('edfTo').value || a, f = $('edfFmt').value; if (b < a) { var x = a; a = b; b = x; }
    toast('Preparing the zip - the download starts in a moment' + (f === 'xlsx' ? ' (Excel files take a little longer).' : '.'));
    window.location.href = API + BASE + '/zip?from_date=' + encodeURIComponent(a) + '&to_date=' + encodeURIComponent(b) + '&fmt=' + f;
  };
  window.edfDelete = function (date) {
    var f = S.list.filter(function (x) { return x.date === date; })[0]; if (!f) return;
    confirmBox('Delete ' + f.date_text + '?', 'The day is removed from the list. The file is kept in a "versions" folder on the server, not destroyed.', 'Delete', function () {
      ask('Delete data file ' + f.date_text, function (pw) {
        post(BASE + '/delete', { date: date, password: pw }).then(function (j) {
          if (j && j.ok) { toast(f.date_text + ' deleted.'); load(); } else toast((j && (j.error || j.detail)) || 'Not deleted.', 'err');
        });
      });
    });
  };

  // ───────────────────────── import ─────────────────────────
  window.edfPick = function (folder) {
    var old = $('edfInput'); if (old) old.remove();
    var inp = document.createElement('input'); inp.type = 'file'; inp.id = 'edfInput'; inp.style.display = 'none';
    if (folder) { inp.setAttribute('webkitdirectory', ''); inp.setAttribute('directory', ''); } else { inp.multiple = true; inp.accept = '.csv'; }
    inp.onchange = function () { var fl = [].slice.call(inp.files); inp.remove(); stage(fl, folder); };
    document.body.appendChild(inp); inp.click();
  };
  function bindDrop() {
    var dz = $('edfDz'); if (!dz) return;
    ['dragenter', 'dragover'].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.add('over'); }); });
    ['dragleave', 'drop'].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.remove('over'); }); });
    dz.addEventListener('drop', function (e) { var fl = [].slice.call((e.dataTransfer && e.dataTransfer.files) || []); if (fl.length) stage(fl, false); });
  }

  function stage(files, folder) {
    var ok = {}, ignored = 0, dups = 0, seen = [];
    files.forEach(function (f) {
      var key = dateOf(f.name);
      if (!key) { ignored++; if (seen.length < 3) seen.push(f.name); return; }
      if (ok[key]) { dups++; if ((f.lastModified || 0) <= (ok[key].file.lastModified || 0)) return; }   // same day twice: keep the newest copy
      ok[key] = { date: key, file: f, path: f.webkitRelativePath || f.name };
    });
    S.staged = Object.keys(ok).sort().map(function (k) { return ok[k]; });
    S.stagedInfo = { ignored: ignored, dups: dups, total: files.length, folder: !!folder, seen: seen };
    S.results = null;
    paintStage();
  }

  function stored(date) { return S.list.filter(function (f) { return f.date === date; })[0]; }

  function paintStage() {
    var el = $('edfStage'); if (!el) return;
    var st = S.staged, info = S.stagedInfo || {};
    if (!st.length && !S.results) {
      el.innerHTML = info.total ? '<div class="ent-msg" style="color:var(--amber);margin-top:10px">No data file found among the ' + info.total + ' file(s) chosen. The file name must contain the date as <b>DDMMYYYY</b> (day, month, year), e.g. <span style="font-family:var(--mono)">DATA_FILE_15122026.csv</span> = 15-12-2026. ' +
        'Also accepted: <span style="font-family:var(--mono)">DATA_FILE_15-12-2026.csv</span>, <span style="font-family:var(--mono)">DATA_FILE_2026-12-15.csv</span>.' +
        ((info.seen || []).length ? '<br>Names seen: <span style="font-family:var(--mono)">' + esc(info.seen.join(', ')) + (info.ignored > info.seen.length ? ' …' : '') + '</span>' : '') + '</div>' : '';
      return;
    }
    if (S.results) { paintResults(el); return; }
    var nNew = st.filter(function (x) { return !stored(x.date); }).length, nStored = st.length - nNew;
    el.innerHTML = '<div style="margin-top:12px"><div class="edf-sub" style="margin-bottom:6px"><b>' + st.length + '</b> data file(s) found' + (info.folder ? ' in the folder' : '') + ': <b>' + nNew + '</b> new, <b>' + nStored + '</b> already stored' +
        (info.ignored ? ' · ' + info.ignored + ' other file(s) ignored' : '') + (info.dups ? ' · ' + info.dups + ' same-day copy skipped' : '') + '.</div>' +
      '<div class="edf-scroll" style="max-height:200px"><table class="edf-tbl"><thead><tr><th>Date</th><th>File</th><th>Size</th><th>On the server</th></tr></thead><tbody>' +
      st.map(function (x) {
        var s = stored(x.date);
        return '<tr><td>' + dmy(x.date) + '</td><td style="font-family:var(--mono);font-size:11px;overflow-wrap:anywhere">' + esc(x.path) + '</td><td>' + kb(x.file.size) + '</td><td>' +
          (s ? '<span class="edf-tag edf-dim">stored (' + num(s.rows) + ' rows) - skipped if identical</span>' : '<span class="edf-tag edf-ok">new</span>') + '</td></tr>';
      }).join('') + '</tbody></table></div>' +
      '<label style="display:flex;gap:8px;align-items:center;font-size:12.5px;margin:10px 0"><input type="checkbox" id="edfRepl"> Replace a stored day that differs <span style="color:var(--dim)">(asks for the console password; the old file is kept in "versions")</span></label>' +
      '<div style="display:flex;gap:8px"><button class="sa-save" id="edfGo" data-no-busy="1" style="flex:1" onclick="edfGo()">⬆ Import ' + st.length + ' file(s)</button><button class="sa-tool" data-no-busy="1" onclick="edfClear()">Clear</button></div></div>';
  }
  window.edfClear = function () { S.staged = []; S.results = null; paintStage(); };

  window.edfGo = function () {
    if (S.busy || !S.staged.length) return;
    var repl = !!($('edfRepl') && $('edfRepl').checked);
    if (repl) ask('Replace stored data files that differ', function (pw) { run(true, pw); }); else run(false, '');
  };

  function run(repl, pw) {
    S.busy = true;
    var list = S.staged.slice(), res = { added: [], same: [], replaced: [], failed: [] }, i = 0;
    var el = $('edfStage');
    function progress() { if (el && $('edfStage') === el) el.innerHTML = '<div class="ent-msg" style="margin-top:12px"><span class="ent-spin"></span>Importing ' + Math.min(i + 1, list.length) + ' of ' + list.length + '…</div>'; }
    function next() {
      if (i >= list.length) { S.busy = false; S.results = res; S.staged = []; paintStage(); load(); finish(res); return; }
      progress();
      var x = list[i], h = { 'Content-Type': 'text/csv' };
      if (repl) h['X-Pw'] = pw;
      fetch(API + BASE + '/upload?name=' + encodeURIComponent(x.file.name) + '&replace=' + (repl ? 1 : 0), { method: 'POST', headers: h, body: x.file })
        .then(function (r) { return r.json().catch(function () { return { ok: false, error: 'HTTP ' + r.status }; }); })
        .then(function (j) {
          var st = j && j.status;
          if (j && j.ok && (st === 'added' || st === 'same' || st === 'replaced')) res[st].push(x); else res.failed.push({ x: x, err: (j && (j.error || j.detail)) || 'not saved' });
        })
        .catch(function (e) { res.failed.push({ x: x, err: 'upload failed: ' + (e && e.message || e) }); })
        .then(function () { i++; next(); });
    }
    next();
  }

  function finish(r) {
    var n = r.added.length + r.replaced.length;
    toast(n + ' file(s) saved' + (r.same.length ? ', ' + r.same.length + ' already there' : '') + (r.failed.length ? ', ' + r.failed.length + ' not saved' : '') + '.', r.failed.length ? (n ? 'warn' : 'err') : 'ok');
  }

  function paintResults(el) {
    var r = S.results, n = r.added.length + r.replaced.length;
    var h = '<div style="margin-top:12px"><div class="ent-msg" style="color:' + (r.failed.length ? 'var(--amber)' : 'var(--green)') + '">' +
      '<b>' + r.added.length + '</b> added' + (r.replaced.length ? ' · <b>' + r.replaced.length + '</b> replaced' : '') + ' · <b>' + r.same.length + '</b> already stored (identical)' + (r.failed.length ? ' · <b>' + r.failed.length + '</b> not saved' : '') + '</div>';
    if (n) h += '<div class="edf-sub">Saved: <span style="font-family:var(--mono)">' + esc(r.added.concat(r.replaced).map(function (x) { return dmy(x.date); }).join(', ')) + '</span></div>';
    r.failed.forEach(function (f) { h += '<div class="ent-frow"><span style="color:var(--red)">✕</span><span class="n">' + esc(f.x.path) + ' - ' + esc(f.err) + '</span></div>'; });
    h += '<div style="margin-top:10px"><button class="sa-tool" data-no-busy="1" onclick="edfClear()">OK</button></div></div>';
    el.innerHTML = h;
  }
})();
