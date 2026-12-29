"""
rbac_registry.py - WHAT can be permitted, and which URL needs which permission.
================================================================================
Pure data + pure functions (no DB, no FastAPI), so it can be unit-tested and read
in one sitting.

TO ADD A NEW MODULE / WORKFLOW
  1. Add a row to MODULES (key, display name, group, URL prefixes).
  2. If its URLs need an action the generic rules below get wrong, add an entry to
     OVERRIDES (exact path or path prefix).
  3. Run `python -m pytest tests/test_rbac.py` - the coverage test fails if any route
     of the app is not classified, so a new endpoint can never ship unprotected.
Nothing else: the admin matrix, the /rbac/me payload and the middleware all read
this registry.
"""

ACTIONS = ["VIEW", "EXECUTE", "DOWNLOAD", "UPLOAD", "EDIT", "DELETE", "SCHEDULE", "MANAGE", "APPROVE"]

# --- special route classes ----------------------------------------------------
PUBLIC = "PUBLIC"        # reachable without signing in (login page, health, static login assets)
AUTHED = "AUTHED"        # any signed-in, active user (page shell, own profile, logout)

# Modules only a Super Admin / Admin may ever hold (role ceilings use this).
ADMIN_ONLY_MODULES = {"users", "roles", "audit", "system_settings"}

# key, name, group, [url prefixes - longest prefix wins]
MODULES = [
    # ---- dashboards / information
    ("ops_dashboard", "Dashboard & Operations Overview", "Dashboard",
        ["/ops/summary", "/ops/health", "/ops/timeline", "/ops/overview", "/ops/history", "/ops/brief",
         "/ops/progress", "/ops/locks", "/ops/card-locks", "/ops/tcs-status", "/ops/downloads",
         "/ops/file-roots", "/ops/files", "/ops/file", "/daily-summary", "/folder-readiness",
         "/report-image", "/agent-log", "/calendar"]),
    ("ai_assistant", "AI Assistant / Ask", "Dashboard",
        ["/ask", "/agent", "/agent-chat-stream", "/ops/ask", "/upload-file"]),
    ("data_query", "Data Query (files / database)", "Dashboard", ["/query-file", "/ask-data"]),
    ("knowledge_base", "Knowledge Base & Code Index", "Dashboard",
        ["/kb", "/indexed-code", "/rebuild-code-index"]),
    ("work_tracker", "Work Tracker", "Dashboard", ["/tracker"]),
    # ---- processes (one per Process Center card / pipeline)
    ("short_allocation", "Short Allocation", "Processes", ["/sa"]),
    ("peak_margin", "Peak Margin", "Processes", ["/peak-margin-stream", "/run", "/approve-send"]),
    ("concentration", "Concentration", "Processes",
        ["/concentration-download-stream", "/concentration-compute-stream", "/run/concentration"]),
    ("ctcl_vs_nmass", "CTCL vs NMASS", "Processes", ["/ctcl", "/ctcl-vs-nmass-stream"]),
    ("margin_shortage", "Margin Shortage (15-min)", "Processes", ["/ms15"]),
    ("allocation_report", "Allocation Report", "Processes", ["/alloc", "/ms15/alloc"]),
    ("r1_r2", "R1-R2 Comparison", "Processes", ["/r1r2"]),
    ("reconciliation", "Reconciliation", "Processes", ["/reco"]),
    ("cli_prudential", "Client Prudential Limit", "Processes", ["/cli"]),
    ("probable", "PROBABLE", "Processes", ["/probable"]),
    ("physical_delivery", "Physical Delivery", "Processes", ["/pd"]),
    ("live_allocation", "Live Allocation Capture", "Processes", ["/live-alloc"]),
    ("mcx_cash", "MCX Cash Maintenance", "Processes", ["/mcx-cash"]),
    ("mcx_comm_limit", "MCX Comm Limit", "Processes", ["/mcx-comm"]),
    ("ncdex_comm_limit", "NCDEX Comm Limit", "Processes", ["/ncdex-comm"]),
    ("ncomm_limit", "NSE Comm Limit File", "Processes", ["/ncomm"]),
    ("pl_derivative", "Profit Loss Derivative", "Processes", ["/pld"]),
    ("mtf_concentration", "MTF Concentration", "Processes", ["/mtf-conc"]),
    ("mtf_order_file", "MTF Order File", "Processes", ["/mtf-order", "/mtf-order-stream"]),
    ("mtf_impact_cost", "MTF Impact Cost", "Processes", ["/mtfic"]),
    ("cnc_f11", "CNC F11", "Processes", ["/cnc-f11", "/cnc-f11-stream"]),
    ("payout_check", "Payout Check / Inspection", "Processes",
        ["/payout-check", "/payout-inspection-daily-stream", "/payout-inspection-client-stream"]),
    ("obligation", "Obligation Report", "Processes", ["/obligation"]),
    ("tpp", "Tentative Payin Payout", "Processes", ["/tpp"]),
    ("margin_shortfall_track", "Margin Shortfall Track", "Processes", ["/margin-track"]),
    ("enterprise_risk", "Enterprise Risk Report", "Processes", ["/entrisk", "/entrisk-data"]),
    ("files_76", "76 Files Downloader", "Processes", ["/files70"]),
    ("daycards", "Master File / SA04 / EODSAR cards", "Processes", ["/daycards"]),
    ("update_limits", "Update Limits Data", "Processes", ["/ulimits"]),
    ("ftp_download", "FTP Download", "Processes", ["/ftp-download-stream"]),
    ("captcha_balance", "Captcha Balance / Auto-solve", "Processes", ["/captcha"]),
    # ---- buttons in the top bar of the console (each its own switch)
    ("top_upload_common", "Upload Common Files (top-bar button)", "Top Bar", ["/common/upload"]),
    ("top_tcs_bancs", "TCS BANCS status & MCX download-mode switch (top bar)", "Top Bar",
        ["/ops/tcs-status", "/ops/mcx-download-mode"]),
    ("top_autofill", "AUTOFILL - captcha auto-fill switch (top bar)", "Top Bar",
        ["/captcha/auto", "/captcha/token-auto"]),
    ("top_change_contact", "Change email / number (top bar)", "Top Bar", ["/sched/contacts"]),
    # ---- files, backups, calendar
    ("common_files", "Common Files (page)", "Files & Backup", ["/common"]),
    ("backups", "Backups & Archive", "Files & Backup",
        ["/backup-archive", "/backup-db", "/px/backup", "/px/backup-types", "/px/lookup",
         "/px/client-lookup", "/px/cli-client-lookup", "/px/backfill-db", "/px/backfill-fix-cli-dates",
         "/px/cli-delete-backup-rows", "/sa/backup", "/sa/db", "/sa/client-peak-lookup",
         "/sa/backfill-db", "/ctcl/backfill-db", "/sa/browse-folder"]),
    ("calendar_holidays", "Holidays & Special Days", "Files & Backup",
        ["/reco/holidays", "/special-days"]),
    # ---- automation
    ("scheduler", "Scheduler / Automation Center", "Automation", ["/sched"]),
    # ---- administration (Admin / Super Admin only)
    ("system_settings", "System Settings (identity, tokens, alert numbers)", "Administration",
        ["/ops/eclear-id", "/ops/mail-identity", "/ops/mcx-download-mode", "/alert-numbers"]),
    ("users", "User Management", "Administration", ["/rbac/users"]),
    ("roles", "Roles & Permissions", "Administration", ["/rbac/roles", "/rbac/permissions", "/rbac/modules"]),
    ("audit", "Audit Log", "Administration", ["/rbac/audit", "/ops/audit"]),
]

MODULE_KEYS = [m[0] for m in MODULES]
MODULE_NAME = {m[0]: m[1] for m in MODULES}
MODULE_GROUP = {m[0]: m[2] for m in MODULES}

# /px/* routes carry `?pipe=<key>`; the module is the pipeline's own module
PIPE_MODULE = {
    "ctcl": "ctcl_vs_nmass", "cli": "cli_prudential", "r1r2": "r1_r2", "reco": "reconciliation",
    "mtfic": "mtf_impact_cost", "alloc": "allocation_report", "ms15": "margin_shortage",
    "probable": "probable", "physdel": "physical_delivery", "physdelfile": "physical_delivery",
    "liveallocation": "live_allocation", "mcxcash": "mcx_cash", "mcxcomm": "mcx_comm_limit",
    "ncdexcomm": "ncdex_comm_limit", "ncomm": "ncomm_limit", "pld": "pl_derivative", "mtfconc": "mtf_concentration", "mtfof": "mtf_order_file",
    "cncf11": "cnc_f11", "payoutchk": "payout_check", "obligation": "obligation", "tpp": "tpp",
    "mst": "margin_shortfall_track", "entrisk": "enterprise_risk", "captchabal": "captcha_balance",
    "files70": "files_76", "dc_master": "daycards", "dc_sa": "daycards", "dc_eodsar": "daycards",
}

# ----------------------------------------------------------------------------
# Route classification
# ----------------------------------------------------------------------------
PUBLIC_PREFIXES = ("/login", "/platform/login/", "/health", "/favicon", "/auth/login",
                   "/auth/cert-installer.bat", "/auth/cert-available")
AUTHED_EXACT = {"/", "/legacy", "/auth/me", "/auth/logout", "/auth/change-password", "/rbac/me",
                "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
AUTHED_PREFIXES = ("/platform",)          # css/js shell (login assets are PUBLIC above)

# Exact-path overrides  {(METHOD or "*", path): (module, action)}  - checked before the rules
OVERRIDES = {
    ("*", "/pld/search"): ("pl_derivative", "DOWNLOAD"),      # the data leaves only by e-mail - that is a download
    ("*", "/pld/fetch"): ("pl_derivative", "EXECUTE"),
    ("*", "/approve-send"): ("peak_margin", "APPROVE"),
    # top-bar "Change email / number" (lives under /sched but is its own switch)
    ("*", "/sched/contacts/info"): ("top_change_contact", "VIEW"),
    ("*", "/sched/contacts/scan"): ("top_change_contact", "VIEW"),
    ("*", "/sched/contacts/history"): ("top_change_contact", "VIEW"),
    ("*", "/sched/contacts/replace"): ("top_change_contact", "EDIT"),
    ("*", "/sched/contacts/undo"): ("top_change_contact", "EDIT"),
    ("*", "/sa/missing-file/decision"): ("short_allocation", "APPROVE"),
    ("*", "/ms15/alloc/prompt/answer"): ("allocation_report", "EXECUTE"),
    ("*", "/px/config"): None,                                   # decided below (GET VIEW / POST MANAGE)
    ("*", "/sa/credentials"): ("short_allocation", "MANAGE"),
    ("*", "/sa/auth"): ("short_allocation", "EXECUTE"),
    ("*", "/sa/backup/copy"): ("backups", "DOWNLOAD"),
    ("*", "/sa/backup/list"): ("backups", "VIEW"),
    ("*", "/sa/backup/default-dest"): ("backups", "VIEW"),
    ("*", "/sa/browse-folder"): ("backups", "VIEW"),
    ("*", "/sa/db/files"): ("backups", "VIEW"),
    ("*", "/sa/db/file"): None,                                  # GET DOWNLOAD / DELETE DELETE
    ("*", "/sa/db/restore"): ("backups", "MANAGE"),
    ("*", "/sa/client-peak-lookup"): ("backups", "VIEW"),
    ("*", "/sa/backfill-db"): ("backups", "MANAGE"),
    ("*", "/ctcl/backfill-db"): ("backups", "MANAGE"),
    ("*", "/px/backfill-fix-cli-dates"): ("backups", "MANAGE"),
    ("*", "/px/cli-delete-backup-rows"): ("backups", "DELETE"),
    ("*", "/px/advance-run"): None,                              # pipe module, EDIT
    ("*", "/px/backfill-db"): ("backups", "MANAGE"),
    ("*", "/px/backup/copy"): ("backups", "DOWNLOAD"),
    ("*", "/ctcl/run-log"): ("ctcl_vs_nmass", "EXECUTE"),
    ("*", "/ctcl/wa-config"): None,
    ("*", "/kb/reindex"): ("knowledge_base", "MANAGE"),
    ("*", "/rebuild-code-index"): ("knowledge_base", "MANAGE"),
    ("*", "/ops/locks/stream"): ("ops_dashboard", "VIEW"),
    ("*", "/common/mtfposition/fetch"): ("common_files", "EXECUTE"),
    ("*", "/common/ftp/fetch"): ("common_files", "EXECUTE"),
    ("*", "/common/other/delete"): ("common_files", "DELETE"),
    ("*", "/reco/holidays/add"): ("calendar_holidays", "EDIT"),
    ("*", "/reco/holidays/remove"): ("calendar_holidays", "DELETE"),
    ("*", "/special-days/add"): ("calendar_holidays", "EDIT"),
    ("*", "/special-days/remove"): ("calendar_holidays", "DELETE"),
    ("*", "/ops/ask"): ("ai_assistant", "EXECUTE"),
    ("*", "/ask"): ("ai_assistant", "EXECUTE"),
    ("*", "/agent"): ("ai_assistant", "EXECUTE"),
    ("*", "/agent-chat-stream"): ("ai_assistant", "EXECUTE"),
    ("*", "/upload-file"): ("ai_assistant", "UPLOAD"),
    ("*", "/query-file"): ("data_query", "VIEW"),
    ("*", "/ask-data"): ("data_query", "VIEW"),
    ("*", "/ops/audit"): ("audit", "VIEW"),
    ("*", "/entrisk/screener"): ("enterprise_risk", "EXECUTE"),
    ("*", "/mtfic/unlock"): ("mtf_impact_cost", "MANAGE"),
    ("*", "/run/concentration"): ("concentration", "EXECUTE"),
    ("*", "/concentration-download-stream"): ("concentration", "EXECUTE"),
    ("*", "/concentration-compute-stream"): ("concentration", "EXECUTE"),
    ("*", "/ctcl-vs-nmass-stream"): ("ctcl_vs_nmass", "EXECUTE"),
    ("*", "/ctcl/token/answer"): ("ctcl_vs_nmass", "EXECUTE"),
    ("*", "/sa/token/answer"): ("short_allocation", "EXECUTE"),
}

_EXEC_WORDS = ("run", "run-stream", "stream", "start", "stop", "skip", "advance-run", "unlock",
               "fetch", "resend", "arm", "disarm", "test", "test-alert", "override", "backfill",
               "reindex", "rebuild", "mark-run-done", "mark-variant", "merge-start", "merge-cancel",
               "cancel", "ack", "merge-ack", "answer", "verify", "slot", "tokens", "switch",
               "unlock-code", "check", "load", "store-today",
               "manual", "intra_test", "run-old-auth", "run-old-stream", "run-full-stream",
               "run-new-stream", "run-all-stream", "run-log", "post-email-stream",
               "common-housekeep", "mark-done", "followup")
_DOWNLOAD_WORDS = ("file", "get", "zip", "download", "output", "output-file", "xlsx", "client.xlsx",
                   "full", "image", "las-wa-image", "merge-file", "download-filtered",
                   "download-merged", "range", "zip-range")
_UPLOAD_WORDS = ("upload", "upload-chunk", "upload-finalize", "import-local", "find-and-import")
_DELETE_WORDS = ("delete", "remove", "clear")
_EDIT_WORDS = ("settings", "config", "percent", "file-percent", "wa-config", "mcx-source", "people",
               "save", "apply", "inspect", "dismiss", "mark-read", "credentials", "token-auto",
               "auto")
_MANAGE_WORDS = ("credentials", "password", "unlock-code", "tokens", "eclear-id")
_APPROVE_WORDS = ("approve", "approve-send", "decision")


def _segments(path):
    return [s for s in path.lower().split("/") if s]


def infer_action(method, path):
    """Generic rule on the WORDS of the path (any segment, so /x/<id>/delete works), then the HTTP method.
    Unknown writes fall back to EDIT (not executable, not downloadable) - the conservative choice."""
    method = (method or "GET").upper()
    segs = _segments(path)
    last = segs[-1] if segs else ""
    anyw = lambda words: any(s in words for s in segs)
    if method == "DELETE":
        return "DELETE"
    if anyw(_APPROVE_WORDS):
        return "APPROVE"
    if anyw(_DELETE_WORDS):
        return "DELETE"
    if any(s.endswith("-stream") for s in segs) or last in ("run", "stop", "start", "skip") \
            or last.endswith(("-stop", "-resend", "-skip", "-run")):
        return "EXECUTE"      # *-stream = a live run (incl. "download-stream": pulls from a portal, not a file serve)
    if anyw(_UPLOAD_WORDS) or any("upload" in s for s in segs):
        return "UPLOAD"
    if anyw(("zip", "download", "download-merged", "download-filtered", "merge-file")):
        return "DOWNLOAD"                                    # builds / serves a file, whatever the method
    if last in _MANAGE_WORDS and method != "GET":
        return "MANAGE"
    if method == "GET" and (anyw(_DOWNLOAD_WORDS) or last.endswith(".xlsx") or last.endswith(".bat")):
        return "DOWNLOAD"
    if anyw(_EXEC_WORDS) or last.startswith("run-") or last.endswith("-run"):
        return "EXECUTE"
    if method == "GET":
        return "VIEW"
    return "EDIT"


def module_for_path(path, query_pipe=""):
    """Longest-prefix module match. /px/* generic pipeline routes use ?pipe=."""
    p = path or "/"
    best, blen = None, -1
    for key, _n, _g, prefixes in MODULES:
        for pre in prefixes:
            if (p == pre or p.startswith(pre + "/") or p.startswith(pre + "-")) and len(pre) > blen:
                best, blen = key, len(pre)
    if (p.startswith("/px/") and best is None) or p in _PX_GENERIC:
        return PIPE_MODULE.get((query_pipe or "").strip().lower())      # None if unknown pipe
    return best


_PX_GENERIC = ("/px/run-stream", "/px/stop", "/px/logs", "/px/latest-log", "/px/log",
               "/px/explain-error", "/px/status", "/px/config", "/px/upload", "/px/advance-run")


def classify(method, path, query_pipe=""):
    """-> PUBLIC | AUTHED | (module_key, ACTION) | None (unmapped => denied in enforce mode).

    Special: for generic /px routes whose pipe is unknown/missing, returns ("*px*", action) so the
    middleware can read the pipe from the request body, or deny.
    """
    method = (method or "GET").upper()
    path = path or "/"
    if path.startswith(PUBLIC_PREFIXES):
        return PUBLIC
    if path in AUTHED_EXACT or path.startswith(AUTHED_PREFIXES):
        return AUTHED
    if path.startswith("/rbac/"):
        return None                       # own router checks per endpoint (admin APIs)
    ov = OVERRIDES.get(("*", path)) or OVERRIDES.get((method, path))
    if ov:
        return ov
    if path.startswith("/ctcl/run-log/") and method == "GET":          # reading a saved log
        return ("ctcl_vs_nmass", "VIEW")
    if path.startswith("/run/") and path != "/run/concentration":      # /run/<index> = peak margin step
        return ("peak_margin", "EXECUTE")
    if path.startswith("/peak-margin-stream/"):
        return ("peak_margin", "EXECUTE")
    # scheduler
    if path.startswith("/sched"):
        if method == "GET":
            return ("scheduler", "VIEW")
        low = path.lower()
        if any(w in low for w in ("delete", "remove")):
            return ("scheduler", "DELETE")
        return ("scheduler", "SCHEDULE")
    act = infer_action(method, path)
    # specific exact rules that depend on method
    if path == "/px/config":
        act = "VIEW" if method == "GET" else "MANAGE"
    elif path == "/sa/db/file":
        act = "DOWNLOAD" if method == "GET" else "DELETE"
    elif path == "/px/advance-run":
        act = "EDIT"
    elif path.endswith("/credentials"):
        act = "MANAGE"
    elif path in ("/ctcl/wa-config", "/ms15/shortage-wa-config", "/pd/wa-config"):
        act = "VIEW" if method == "GET" else "EDIT"
    # system-settings reads are MANAGE (they expose tokens/identities)
    mod = module_for_path(path, query_pipe)
    if mod == "system_settings":
        act = "VIEW" if method == "GET" else "MANAGE"
    if mod is None:
        if path.startswith("/px/"):
            return ("*px*", act)
        return None
    return (mod, act)


def is_valid_pair(module, action):
    return module in MODULE_KEYS and action in ACTIONS


# ----------------------------------------------------------------------------
# Default roles
# ----------------------------------------------------------------------------
ALL_PROCESS_MODULES = [m[0] for m in MODULES if m[2] in ("Processes", "Files & Backup", "Dashboard", "Automation", "Top Bar")]

DEFAULT_ROLES = [
    # key, name, description, level, ceiling (actions the role may ever hold; None = all)
    ("super_admin", "Super Admin", "Full control. Cannot be limited.", 100, None),
    ("admin", "Admin", "Manages users and assigned modules. Never Super Admin.", 80,
     ["VIEW", "EXECUTE", "DOWNLOAD", "UPLOAD", "EDIT", "DELETE", "SCHEDULE", "MANAGE", "APPROVE"]),
    ("operator", "Operator", "Executes the workflows assigned to them.", 40,
     ["VIEW", "EXECUTE", "DOWNLOAD", "UPLOAD", "EDIT", "SCHEDULE", "APPROVE"]),
    ("viewer", "Viewer", "Read-only access to assigned modules.", 10, ["VIEW"]),
]


def default_role_permissions():
    """Baseline grants per role (the dashboard can refine them; per-user overrides sit on top)."""
    admin = {}
    for m in ALL_PROCESS_MODULES:
        admin[m] = ["VIEW", "EXECUTE", "DOWNLOAD", "UPLOAD", "EDIT", "SCHEDULE", "APPROVE"]
    admin["users"] = ["VIEW", "EDIT", "MANAGE"]
    admin["audit"] = ["VIEW"]
    admin["system_settings"] = ["VIEW"]
    admin["roles"] = ["VIEW"]
    operator = {"ops_dashboard": ["VIEW"], "work_tracker": ["VIEW", "EDIT"]}
    viewer = {"ops_dashboard": ["VIEW"]}
    return {"admin": admin, "operator": operator, "viewer": viewer}


# ----------------------------------------------------------------------------
# AI agent tools -> permission
# ----------------------------------------------------------------------------
AGENT_TOOL_PERMISSION = {
    "lookup_rule": ("knowledge_base", "VIEW"),
    "calculate_penalty": ("knowledge_base", "VIEW"),
    "list_output_files": ("ops_dashboard", "VIEW"),
    "read_output_file": ("data_query", "VIEW"),
    "run_peak_margin": ("peak_margin", "EXECUTE"),
    "run_concentration": ("concentration", "EXECUTE"),
    "run_ctcl": ("ctcl_vs_nmass", "EXECUTE"),
    "run_mtf_order": ("mtf_order_file", "EXECUTE"),
    "run_cnc_f11": ("cnc_f11", "EXECUTE"),
    "run_ftp_download": ("ftp_download", "EXECUTE"),
    "ask_data": ("data_query", "VIEW"),
    "analyze_file": ("data_query", "VIEW"),
    "search_code": ("knowledge_base", "VIEW"),
    "daily_summary": ("ops_dashboard", "VIEW"),
    "explain_column": ("knowledge_base", "VIEW"),
    "explain_client": ("data_query", "VIEW"),
    "list_indexed_code": ("knowledge_base", "VIEW"),
    "check_input_readiness": ("ops_dashboard", "VIEW"),
    "list_uploaded_files": ("ai_assistant", "VIEW"),
    "read_uploaded_file": ("ai_assistant", "VIEW"),
}
