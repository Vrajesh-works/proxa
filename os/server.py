"""JobHunt OS: local dashboard server for the JobHunt folder.

Reads the routines' logs (tracker.csv, outreach/outreach.csv, inbox.csv) on every
request, serves per-job files from applications/, and stores dashboard edits in
os/overrides.json. Binds to 127.0.0.1 only. Standard library only.
"""

import csv
import json
import os
import re
import sys
import tempfile
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
OS_DIR = ROOT / "os"
APPS_DIR = ROOT / "applications"
TRACKER = ROOT / "tracker.csv"
OUTREACH = ROOT / "outreach" / "outreach.csv"
INBOX = ROOT / "inbox.csv"
OVERRIDES = OS_DIR / "overrides.json"
CONFIG = ROOT / "profile" / "config.md"

HOST, PORT = "127.0.0.1", 8765

# Pipeline stages in order. Inbox events and overrides move a job along this list.
STAGES = ["Applied", "Reached out", "Replied", "Assessment", "Interview", "Offer", "Rejected"]
EVENT_STAGE = {
    "OUTREACH_REPLY": "Replied",
    "ASSESSMENT": "Assessment",
    "INTERVIEW": "Interview",
    "OFFER": "Offer",
    "REJECTION": "Rejected",
}
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".tex": "text/plain; charset=utf-8",
}
OVERRIDE_FIELDS = {"stage", "note", "followed_up"}

overrides_lock = threading.Lock()


def read_csv(path):
    """Read a CSV log as a list of dicts; a missing or empty file gives []."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f)]


def read_config():
    """'- Key: value' lines from profile/config.md (private, written by SETUP.md), keys lowercased."""
    try:
        text = CONFIG.read_text(encoding="utf-8")
    except OSError:
        return {}
    return {m[1].strip().lower(): m[2].strip() for m in re.finditer(r"^- ([^:\n]+):[ \t]*(.*)$", text, re.M)}


def read_overrides():
    if not OVERRIDES.exists():
        return {}
    try:
        return json.loads(OVERRIDES.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def write_overrides(data):
    """Atomic write so a crash never leaves a half-written file."""
    fd, tmp = tempfile.mkstemp(dir=OS_DIR, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, OVERRIDES)


def norm_company(name):
    name = name.lower()
    name = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|technologies|labs)\b\.?", "", name)
    return re.sub(r"[^a-z0-9]", "", name)


def day_of(value):
    """First YYYY-MM-DD in a timestamp string, or ''."""
    m = re.search(r"\d{4}-\d{2}-\d{2}", value or "")
    return m.group(0) if m else ""


def job_folder(resume_pdf):
    """Relative applications/ folder of a job from its Resume PDF column."""
    parts = resume_pdf.replace("\\", "/").strip().split("/")
    if parts[0].lower() == "applications" and len(parts) >= 3:
        return "/".join(parts[1:-1])
    return ""


def folder_files(folder):
    path = APPS_DIR / folder
    if not folder or not path.is_dir():
        return []
    return sorted(p.name for p in path.iterdir() if p.is_file() and p.suffix.lower() in CONTENT_TYPES)


def build_data():
    tracker = read_csv(TRACKER)
    outreach = read_csv(OUTREACH)
    inbox = read_csv(INBOX)
    overrides = read_overrides()
    config = read_config()
    goal = config.get("daily application goal", "")
    daily_goal = int(goal) if goal.isdigit() else 50
    today = datetime.now().strftime("%Y-%m-%d")

    outreach_by_url, outreach_by_company = {}, {}
    for row in outreach:
        outreach_by_url.setdefault(row.get("Job URL", ""), []).append(row)
        outreach_by_company.setdefault(norm_company(row.get("Company", "")), []).append(row)

    inbox_by_url, inbox_by_company = {}, {}
    for row in inbox:
        if row.get("Job URL"):
            inbox_by_url.setdefault(row["Job URL"], []).append(row)
        else:
            inbox_by_company.setdefault(norm_company(row.get("Company", "")), []).append(row)

    jobs = []
    for row in tracker:
        url = row.get("URL", "")
        company_key = norm_company(row.get("Company", ""))
        contacts = outreach_by_url.get(url) or [
            r for r in outreach_by_company.get(company_key, []) if not r.get("Job URL")
        ]
        events = sorted(
            inbox_by_url.get(url, []) + inbox_by_company.get(company_key, []),
            key=lambda e: e.get("Email date", ""),
        )

        stage = ""
        if row.get("Status") == "APPLIED":
            stage = "Applied"
            if any(c.get("Status") == "SCHEDULED" for c in contacts):
                stage = "Reached out"
            for e in events:
                target = EVENT_STAGE.get(e.get("Type", ""))
                if target and (target == "Rejected" or STAGES.index(target) > STAGES.index(stage)):
                    stage = target
        auto_stage = stage
        override = overrides.get(url, {})
        if override.get("stage") in STAGES:
            stage = override["stage"]

        folder = job_folder(row.get("Resume PDF", ""))
        jobs.append({
            "date": day_of(row.get("Run time", "")),
            "run_time": row.get("Run time", ""),
            "company": row.get("Company", ""),
            "title": row.get("Title", ""),
            "url": url,
            "posted": row.get("Posted", ""),
            "match": row.get("Match score", ""),
            "status": row.get("Status", ""),
            "fit": row.get("Fit summary", ""),
            "edits": row.get("Edits made", ""),
            "notes": row.get("Notes", ""),
            "folder": folder,
            "files": folder_files(folder),
            "stage": stage,
            "auto_stage": auto_stage,
            "override": override,
            "contacts": contacts,
            "events": events,
            "last_update": max([day_of(e.get("Email date", "")) for e in events] + [day_of(row.get("Run time", ""))]),
        })

    applied = [j for j in jobs if j["status"] == "APPLIED"]
    by_day = {}
    for j in applied:
        by_day[j["date"]] = by_day.get(j["date"], 0) + 1
    emails = [r for r in outreach if r.get("Status") == "SCHEDULED"]

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "today": today,
        "daily_goal": daily_goal,
        "first_name": config.get("first name", ""),
        "resume_file": config.get("resume pdf file name", ""),
        "stages": STAGES,
        "stats": {
            "applied_total": len(applied),
            "applied_today": by_day.get(today, 0),
            "manual": sum(1 for j in jobs if j["status"] == "LIKED-MANUAL"),
            "skipped": sum(1 for j in jobs if j["status"] in ("SKIPPED", "FAILED CHECK")),
            "emails_scheduled": len(emails),
            "companies_reached": len({norm_company(r.get("Company", "")) for r in emails}),
            "replies": sum(1 for e in inbox if e.get("Type") == "OUTREACH_REPLY"),
            "stage_counts": {s: sum(1 for j in applied if j["stage"] == s) for s in STAGES},
            "by_day": by_day,
        },
        "jobs": jobs,
        "outreach": outreach,
        "inbox": sorted(inbox, key=lambda e: e.get("Email date", ""), reverse=True),
    }


def safe_app_path(rel):
    """Resolve a path under applications/ or return None if it escapes it."""
    target = (APPS_DIR / rel).resolve()
    try:
        target.relative_to(APPS_DIR.resolve())
    except ValueError:
        return None
    return target


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_body(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj):
        self.send_body(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/":
            self.send_body(200, (OS_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/data":
            self.send_json(200, build_data())
        elif path.startswith("/files/"):
            target = safe_app_path(path[len("/files/"):])
            if not target or not target.is_file() or target.suffix.lower() not in CONTENT_TYPES:
                self.send_json(404, {"error": "not found"})
                return
            self.send_body(200, target.read_bytes(), CONTENT_TYPES[target.suffix.lower()])
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):
        # Only accept writes from this dashboard's own page.
        if self.headers.get("Origin", "") != f"http://{HOST}:{PORT}":
            self.send_json(403, {"error": "forbidden"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            self.send_json(400, {"error": "bad json"})
            return

        path = urlparse(self.path).path
        if path == "/api/override":
            url = payload.get("url", "")
            changes = {k: v for k, v in payload.items() if k in OVERRIDE_FIELDS}
            if not url or ("stage" in changes and changes["stage"] not in STAGES + [""]):
                self.send_json(400, {"error": "bad override"})
                return
            with overrides_lock:
                data = read_overrides()
                entry = {**data.get(url, {}), **changes}
                entry = {k: v for k, v in entry.items() if k != "updated_at" and v not in ("", None, False)}
                if entry:
                    data[url] = {**entry, "updated_at": datetime.now().isoformat(timespec="seconds")}
                else:
                    data.pop(url, None)
                write_overrides(data)
            self.send_json(200, {"ok": True})
        elif path == "/api/open-folder":
            target = safe_app_path(payload.get("folder", ""))
            if not payload.get("folder") or not target or not target.is_dir():
                self.send_json(404, {"error": "not found"})
                return
            os.startfile(target)  # opens Windows Explorer
            self.send_json(200, {"ok": True})
        else:
            self.send_json(404, {"error": "not found"})


class Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second copy bind the same port; refuse instead.
    allow_reuse_address = False
    daemon_threads = True


def main():
    url = f"http://{HOST}:{PORT}"
    open_browser = "--no-browser" not in sys.argv
    try:
        server = Server((HOST, PORT), Handler)
    except OSError:
        # Already running (e.g. started at login): just open the dashboard.
        if open_browser:
            webbrowser.open(url)
        return
    print(f"JobHunt OS running at {url} (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
