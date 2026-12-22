/* process-rbac.js - permission-aware behaviour for the embedded Process Center console (dashboard.html).
   Injected at serve time by api.py (dashboard.html itself is never edited).
   UI courtesy only: the server refuses every unpermitted call regardless (core/rbac_mw.py).
     - hides a pipeline's card when the user has no VIEW on it
     - turns Run / Stop / Upload / Email-config into a clear "no permission" message instead of a failed call */
(function () {
  const P = (window.RMS && RMS.perm);
  if (!P) return;
  const MSG = (what, pipe) => "You don't have permission to " + what + (P.PIPE[pipe] ? " this process." : ".");

  function guard(fnName, action, what, pipeArgIndex) {
    const orig = window[fnName];
    if (typeof orig !== "function" || orig.__rbac) return;
    const w = function () {
      const pipe = arguments[pipeArgIndex || 0];
      if (typeof pipe === "string" && !P.canPipe(pipe, action)) { P.deny(MSG(what, pipe)); return; }
      return orig.apply(this, arguments);
    };
    w.__rbac = true;
    window[fnName] = w;
  }
  function wrapAll() {
    guard("pxRun", "EXECUTE", "run");
    guard("pxStop", "EXECUTE", "stop");
    guard("pxConfig", "MANAGE", "change the recipients of");
    guard("pxOpenConfig", "MANAGE", "change the recipients of");
  }

  /* the card that wraps  #pxStatus-<pipe> : the ancestor whose parent holds several pipelines */
  function cardOf(pipe) {
    let el = document.getElementById("pxStatus-" + pipe);
    while (el && el.parentElement) {
      if (el.parentElement.querySelectorAll('[id^="pxStatus-"]').length > 1) return el;
      el = el.parentElement;
    }
    return null;
  }
  function hideCards() {
    Object.keys(P.PIPE).forEach((pipe) => {
      const card = cardOf(pipe);
      if (!card) return;
      const ok = P.canPipe(pipe, "VIEW");
      if (card.hidden === ok) card.hidden = !ok;           // keep the DOM element: other scripts still find it
      card.style.display = ok ? "" : "none";
    });
  }
  function tick() { wrapAll(); if (P.enforced && P.me) hideCards(); }
  document.addEventListener("rms:perm", tick);
  setInterval(tick, 3000);
  tick();
})();
