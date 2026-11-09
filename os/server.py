"""JobHunt OS: local dashboard server for the JobHunt folder.

Reads the routines' logs (tracker.csv, inbox.csv, and outreach/outreach.csv if present) on every
request, serves per-job files from applications/, and stores dashboard edits in
os/overrides.json. Binds to 127.0.0.1 only. Standard library only.
"""

import csv
import json
import os
import re
import shutil
import subprocess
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
# "last_sync" of the Inbox Sync routine; older installs kept it in outreach_state.json.
INBOX_STATES = [ROOT / "inbox_state.json", ROOT / "outreach" / "outreach_state.json"]
OVERRIDES = OS_DIR / "overrides.json"
CHANGES = OS_DIR / "changes.json"  # resume change requests run from the dashboard
CHANGE_LOGS = OS_DIR / "logs"
PREVIEW_CACHE = OS_DIR / "cache"  # view-only PNGs of resumes for phones (never uploaded anywhere)
CONFIG = ROOT / "profile" / "config.md"
ANSWER_BANK = ROOT / "profile" / "answer_bank.md"

HOST, PORT = "127.0.0.1", 8765
# Hosts the dashboard answers to: this PC, and this PC's Tailscale name when the phone reaches it
# through `tailscale serve` (tailnet only; see docs/aside-relay-windows.md). Checking Host blocks
# DNS rebinding, where a web page points its own domain at 127.0.0.1 to read the dashboard.
LOCAL_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
TAILNET_HOST = re.compile(r"^[a-z0-9-]+\.[a-z0-9-]+\.ts\.net(:\d+)?$")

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
    ".png": "image/png",
}
# Home screen install files in os/ (see index.html <head>).
STATIC = {
    "manifest.webmanifest": "application/manifest+json",
    "icon.svg": "image/svg+xml",
    "icon-180.png": "image/png",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
}
# review.md Status values that mean the job is waiting for the candidate -> dashboard status.
REVIEW_STATUS = {"PENDING": "REVIEW", "QUESTIONS": "QUESTIONS"}
# Also shown, but not waiting for the candidate: approved, the routine applies it next run.
QUEUE_STATUS = {**REVIEW_STATUS, "APPROVED": "APPROVED"}
OVERRIDE_FIELDS = {"stage", "note", "followed_up", "archived", "steps"}
# Steps the candidate logs on a job ("Completed the assessment", "Phone screen done").
STEP_KINDS = {"", "assessment_done"}
MAX_STEPS = 100
MAX_STEP_TEXT = 200


def clean_steps(steps):
    """Validated copy of a posted steps list, or None when it is malformed."""
    if not isinstance(steps, list) or len(steps) > MAX_STEPS:
        return None
    out = []
    for step in steps:
        if not isinstance(step, dict):
            return None
        date, text, kind = step.get("date"), step.get("text"), step.get("kind", "")
        if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            return None
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_STEP_TEXT or kind not in STEP_KINDS:
            return None
        out.append({"date": date, "text": text.strip(), **({"kind": kind} if kind else {})})
    return out
# Hard rule 7: never store SSN, bank or payment details.
SENSITIVE_QUESTION = re.compile(r"social security|\bssn\b|bank account|routing number|credit card|card number", re.I)
SENSITIVE_ANSWER = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CHANGE_TIMEOUT = 30 * 60  # seconds

# Headless Claude Code run that applies one change request, as the review chat would.
CHANGE_PROMPT = """You are editing one resume for the JobHunt candidate. This run is non-interactive: nobody can answer questions, so never ask any.

Job folder: applications/{folder}
The candidate's change request, word for word (it is already logged under "Change requests" in review.md; do not log it again):
<request>
{request}
</request>

Do what prompts/resume_review.md says for a "Change" answer, steps 2 and 3. First read every file its FIRST line lists, and that folder's jd.txt and research.md.
- Edit only resume.tex and the resume PDF in that folder. Never edit review.md, tracker.csv, answer_bank.md or any other folder. Never open a browser, apply to a job, or send anything.
- If part of the request would break a rule, make the closest change that keeps every rule.
- Rebuild and verify exactly as prompts/application_routine.md STEP 2 items 3 and 4 say (pdflatex only, one page, every check, pdfinfo). Delete the build leftovers.

Final reply: one or two short plain sentences saying what changed, and which rule blocked any part of the request. No markdown. If the resume could not be rebuilt so it passes every check, start the reply with "FAILED:" and restore the resume to a version that passes."""

overrides_lock = threading.Lock()
review_lock = threading.Lock()
changes_lock = threading.Lock()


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


def inbox_last_sync():
    """When Gmail was last checked for job emails (YYYY-MM-DD HH:MM), or ''."""
    for path in INBOX_STATES:
        try:
            value = json.loads(path.read_text(encoding="utf-8")).get("last_sync", "")
        except (OSError, json.JSONDecodeError, AttributeError):
            continue
        if value:
            value = str(value)
            try:
                # ISO with a UTC offset (the outreach routine wrote "...Z"): show it in local time.
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if parsed.tzinfo:
                    return parsed.astimezone().strftime("%Y-%m-%d %H:%M")
            except ValueError:
                pass
            return value
    return ""


def read_overrides():
    if not OVERRIDES.exists():
        return {}
    try:
        return json.loads(OVERRIDES.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def write_atomic(path, text):
    """Atomic write so a crash never leaves a half-written file. Keeps the text's own newlines."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def write_overrides(data):
    write_atomic(OVERRIDES, json.dumps(data, indent=2, ensure_ascii=False))


def read_changes():
    if not CHANGES.exists():
        return {}
    try:
        return json.loads(CHANGES.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def update_change(folder, **fields):
    with changes_lock:
        data = read_changes()
        data[folder] = {**data.get(folder, {}), **fields}
        write_atomic(CHANGES, json.dumps(data, indent=2, ensure_ascii=False))


def norm_company(name):
    name = name.lower()
    name = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|technologies|labs)\b\.?", "", name)
    return re.sub(r"[^a-z0-9]", "", name)


def day_of(value):
    """First YYYY-MM-DD in a timestamp string, or ''."""
    m = re.search(r"\d{4}-\d{2}-\d{2}", value or "")
    return m.group(0) if m else ""


def job_folder(resume_pdf):
    """Relative applications/ folder of a job from its Resume PDF column.

    The routine logs either a relative path (applications\\<folder>\\<pdf>) or an
    absolute one (C:\\...\\JobHunt\\applications\\<folder>\\<pdf>); accept both.
    """
    parts = [p for p in resume_pdf.replace("\\", "/").strip().split("/") if p]
    lowered = [p.lower() for p in parts]
    if "applications" in lowered:
        i = len(lowered) - 1 - lowered[::-1].index("applications")
        if len(parts) - i >= 3:
            return "/".join(parts[i + 1:-1])
    return ""


def folder_files(folder):
    path = APPS_DIR / folder
    if not folder or not path.is_dir():
        return []
    return sorted(p.name for p in path.iterdir() if p.is_file() and p.suffix.lower() in CONTENT_TYPES)


def review_fields(text):
    """'Key: value' lines of a review.md, keys lowercased; the first occurrence wins."""
    fields = {}
    for m in re.finditer(r"^([A-Za-z][A-Za-z ]*):[ \t]*(.*)$", text, re.M):
        fields.setdefault(m[1].strip().lower(), m[2].strip())
    return fields


def parse_questions(text):
    """Open questions in a review.md.

    The routine writes each as '- <question> | <required or optional> | <field type> | <options>'
    (prompts/application_routine.md STEP 3). A question is answered once a line
    '- <question>: <answer>' exists, which is how answer_questions() records it.
    """
    lines = text.splitlines()
    answered = {l for l in lines if l.startswith("- ") and " | " not in l}
    questions, seen = [], set()
    for line in lines:
        parts = [p.strip() for p in line[2:].split(" | ", 3)] if line.startswith("- ") else []
        if len(parts) != 4 or not parts[1].lower().startswith(("required", "optional")) or parts[0] in seen:
            continue
        seen.add(parts[0])
        if any(a.startswith(f"- {parts[0]}:") for a in answered):
            continue
        options, hint = parts[3], ""
        note = re.search(r"\s*\(([^()]*)\)\s*$", options)
        if note and options.lower() != "free text":
            options, hint = options[:note.start()], note[1]
        if options.strip().lower().startswith("free text") or "free text" in parts[2].lower():
            choices = []
        else:
            # "Yes / No" style, else a comma-separated dropdown list.
            choices = [o.strip() for o in options.split(" / " if " / " in options else ", ") if o.strip()]
        questions.append({
            "text": parts[0],
            "required": parts[1].lower().startswith("required"),
            "type": parts[2],
            "choices": choices,
            "hint": hint,
        })
    return questions


def parse_change_requests(text):
    m = re.search(r"^Change requests:[ \t]*\n((?:- .*\n?)*)", text, re.M)
    return [l[2:].strip() for l in m[1].splitlines()] if m else []


def resume_version(folder, resume_file):
    """Modification time of the job's resume PDF, so the page reloads it after a change."""
    try:
        return int((APPS_DIR / folder / resume_file).stat().st_mtime)
    except (OSError, TypeError):
        return 0


def read_review_queue():
    """Jobs in review: applications/*/review.md with Status PENDING, QUESTIONS or APPROVED.

    The application routine writes review.md (format in prompts/application_routine.md,
    REVIEW QUEUE); these jobs are not in tracker.csv until they are applied or closed.
    """
    items = []
    if not APPS_DIR.is_dir():
        return items
    for path in sorted(APPS_DIR.glob("*/review.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        fields = review_fields(text)
        status = QUEUE_STATUS.get(fields.get("status", "").upper())
        if not status:
            continue
        questions = parse_questions(text) if status == "QUESTIONS" else []
        if status == "QUESTIONS":
            notes = f"{len(questions)} question{'s' if len(questions) != 1 else ''} to answer: " + "; ".join(q["text"] for q in questions) if questions else "Questions to answer"
        elif status == "APPROVED":
            notes = "Approved. The application routine applies it on its next run."
        else:
            notes = "Resume waiting for your review"
        items.append({
            "folder": path.parent.name,
            "status": status,
            "company": fields.get("company", ""),
            "title": fields.get("title", ""),
            "url": fields.get("url", "") or f"review:{path.parent.name}",
            "match": fields.get("match score", ""),
            "fit": fields.get("fit summary", ""),
            "edits": fields.get("edits made", ""),
            "created": fields.get("created", ""),
            "notes": notes,
            "questions": questions,
            "change_requests": parse_change_requests(text),
        })
    return items


def build_data():
    tracker = read_csv(TRACKER)
    outreach = read_csv(OUTREACH)
    inbox = read_csv(INBOX)
    overrides = read_overrides()
    config = read_config()
    goal = config.get("daily application goal", "")
    daily_goal = int(goal) if goal.isdigit() else 50
    today = datetime.now().strftime("%Y-%m-%d")

    # DONE rows only mark a job as finished; they are not contacts.
    outreach = [r for r in outreach if r.get("Status") != "DONE"]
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
    for seq, row in enumerate(tracker):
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
            "id": f"t{seq}",
            "seq": seq,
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

    # After the tracker rows, oldest first, so the newest review item gets the highest seq.
    queue = sorted(read_review_queue(), key=lambda item: item["created"])
    changes = read_changes()
    resume_file = config.get("resume pdf file name", "")
    for seq, item in enumerate(queue, start=len(tracker)):
        jobs.append({
            # Stable across refreshes: seq shifts whenever the routine appends a tracker row.
            "id": "r:" + item["folder"],
            "seq": seq,
            "date": day_of(item["created"]),
            "run_time": item["created"],
            "company": item["company"],
            "title": item["title"],
            "url": item["url"],
            "posted": "",
            "match": item["match"],
            "status": item["status"],
            "fit": item["fit"],
            "edits": item["edits"],
            "notes": item["notes"],
            "folder": item["folder"],
            "files": folder_files(item["folder"]),
            "stage": "",
            "auto_stage": "",
            "override": overrides.get(item["url"], {}),
            "contacts": [],
            "events": [],
            "last_update": day_of(item["created"]),
            "questions": item["questions"],
            "change_requests": item["change_requests"],
            "change": changes.get(item["folder"]),
            "resume_v": resume_version(item["folder"], resume_file),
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
        "resume_file": resume_file,
        "stages": STAGES,
        "stats": {
            "applied_total": len(applied),
            "applied_today": by_day.get(today, 0),
            "manual": sum(1 for j in jobs if j["status"] == "LIKED-MANUAL"),
            "review": sum(1 for j in jobs if j["status"] in REVIEW_STATUS.values()),
            "skipped": sum(1 for j in jobs if j["status"] in ("SKIPPED", "FAILED CHECK")),
            "emails_scheduled": len(emails),
            "companies_reached": len({norm_company(r.get("Company", "")) for r in emails}),
            "replies": sum(1 for e in inbox if e.get("Type") == "OUTREACH_REPLY"),
            "stage_counts": {s: sum(1 for j in applied if j["stage"] == s) for s in STAGES},
            "by_day": by_day,
        },
        "jobs": jobs,
        # Outreach is an optional add-on: the dashboard hides it when no outreach log exists.
        "has_outreach": OUTREACH.exists(),
        "outreach": outreach,
        "inbox": sorted(inbox, key=lambda e: e.get("Email date", ""), reverse=True),
        "inbox_synced": inbox_last_sync(),
    }


# Review actions. The dashboard edits review.md exactly as the review chat does
# (prompts/resume_review.md); the application routine's STEP 0 and REVIEW WAIT then
# apply APPROVED jobs and close REJECTED ones (Not interested on its job site, SKIPPED, CLOSED).

class ReviewError(Exception):
    def __init__(self, message, code=409):
        super().__init__(message)
        self.code = code


def stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def one_line(value, limit=4000):
    """review.md and answer_bank.md are line based: fold newlines and cap the length."""
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def review_path(folder):
    target = safe_app_path(folder) if folder and "/" not in folder and "\\" not in folder else None
    if not target or not (target / "review.md").is_file():
        raise ReviewError("not found", 404)
    return target / "review.md"


def change_running(folder):
    return (read_changes().get(folder) or {}).get("state") == "running"


def edit_review(folder, allowed, edit):
    """Rewrite a review.md whose Status is in `allowed` with edit(text, status_match) -> new text."""
    path = review_path(folder)
    with review_lock:
        text = path.read_text(encoding="utf-8")
        m = re.search(r"^Status:[ \t]*(\S*)[ \t]*$", text, re.M)
        if not m or m[1].upper() not in allowed:
            raise ReviewError("this job is no longer waiting for you")
        write_atomic(path, edit(text, m))


def with_status(text, m, status, *lines):
    """Set Status and append log lines (e.g. 'Approved: <stamp>') at the end of review.md."""
    text = text[:m.start()] + f"Status: {status}" + text[m.end():]
    return text.rstrip("\n") + "\n" + "".join(line + "\n" for line in lines)


def approve_review(folder):
    if change_running(folder):
        raise ReviewError("a resume change is still running; approve it once the new PDF is ready")
    edit_review(folder, {"PENDING"}, lambda t, m: with_status(t, m, "APPROVED", f"Approved: {stamp()}"))


def reject_review(folder, reason=""):
    if change_running(folder):
        raise ReviewError("a resume change is still running; wait for it to finish")
    reason = one_line(reason, 500) or "Rejected in JobHunt OS"
    edit_review(folder, {"PENDING", "QUESTIONS"}, lambda t, m: with_status(t, m, "REJECTED", f"Rejected: {stamp()} {reason}"))


change_start_lock = threading.Lock()


def request_change(folder, request):
    """Log the request under 'Change requests' in review.md, then apply it in the background."""
    request = one_line(request, 2000)
    if not request:
        raise ReviewError("describe the change first", 400)

    def add_request(text, m):
        line = f"- {request} ({stamp()})\n"
        header = re.search(r"^Change requests:[ \t]*\n((?:- .*\n)*)", text, re.M)
        if header:
            return text[:header.end()] + line + text[header.end():]
        q = re.search(r"^Questions:", text, re.M)
        at = q.start() if q else len(text)
        return text[:at] + "Change requests:\n" + line + text[at:]

    with change_start_lock:
        if change_running(folder):
            raise ReviewError("a resume change is already running for this job")
        edit_review(folder, {"PENDING"}, add_request)
        update_change(folder, state="running", request=request, summary="",
                      started=datetime.now().isoformat(timespec="seconds"), finished="")
    threading.Thread(target=run_change, args=(folder, request), daemon=True).start()


def claude_exe():
    # The native installer puts claude in ~/.local/bin, which may be missing from PATH at login.
    name = "claude.exe" if sys.platform == "win32" else "claude"
    return shutil.which("claude") or str(Path.home() / ".local" / "bin" / name)


def run_change(folder, request):
    """Apply one change request with a headless Claude Code run in the JobHunt root."""
    CHANGE_LOGS.mkdir(exist_ok=True)
    log = CHANGE_LOGS / f"{folder}.log"
    cmd = [claude_exe(), "-p", "--output-format", "json", "--permission-mode", "acceptEdits",
           "--allowedTools", "Read,Edit,Write,Bash,Glob,Grep"]
    # GateGuard (a user-level hook) blocks the first edit of each file until facts are typed
    # into the chat; a headless run cannot answer it.
    env = {**os.environ, "ECC_GATEGUARD": "off"}
    state, summary = "failed", ""
    try:
        proc = subprocess.run(
            cmd, input=CHANGE_PROMPT.format(folder=folder, request=request), capture_output=True,
            text=True, encoding="utf-8", errors="replace", cwd=ROOT, env=env, timeout=CHANGE_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        log.write_text(f"$ {' '.join(cmd)}\nexit {proc.returncode}\n\n{proc.stdout}\n\n{proc.stderr}", encoding="utf-8")
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            result = {}
        summary = one_line(result.get("result") or proc.stderr or proc.stdout, 600) or f"Claude exited with code {proc.returncode}"
        if proc.returncode == 0 and not result.get("is_error") and not summary.upper().startswith("FAILED"):
            state = "done"
    except subprocess.TimeoutExpired:
        summary = f"Stopped after {CHANGE_TIMEOUT // 60} minutes without finishing."
    except OSError as e:
        summary = f"Could not start Claude Code ({claude_exe()}): {e}"
    update_change(folder, state=state, summary=summary, finished=datetime.now().isoformat(timespec="seconds"))


def answer_questions(folder, answers):
    """Save the candidate's answers word for word, then set Status: APPROVED.

    Each answer goes to the last section of answer_bank.md (reused on later jobs; the
    routine re-reads the bank before applying) and to review.md as '- <question>: <answer>'.
    Optional questions left blank are recorded as 'leave blank'.
    """
    path = review_path(folder)
    text = path.read_text(encoding="utf-8")
    fields = review_fields(text)
    company = fields.get("company", "")
    given = {one_line(a.get("question"), 1000): one_line(a.get("answer")) for a in answers if isinstance(a, dict)}
    rows = []
    for q in parse_questions(text):
        answer = given.get(q["text"], "")
        if not answer:
            if q["required"]:
                raise ReviewError(f'answer the required question: "{q["text"]}"', 400)
            answer = "leave blank (optional)"
        if SENSITIVE_QUESTION.search(q["text"]) or SENSITIVE_ANSWER.search(answer):
            raise ReviewError("SSN, bank and payment details are never stored; leave that job for yourself", 400)
        rows.append((q["text"], answer))

    if rows:
        name = read_config().get("first name", "the candidate")
        today = datetime.now().strftime("%Y-%m-%d")
        with review_lock:
            bank = ANSWER_BANK.read_text(encoding="utf-8") if ANSWER_BANK.exists() else "# Answer Bank\n"
            headings = re.findall(r"^## (.*)$", bank, re.M)
            if not headings or not headings[-1].lower().startswith("added from"):
                bank = bank.rstrip("\n") + "\n\n## Added from JobHunt OS\n"
            bank = bank.rstrip("\n") + "\n" + "".join(
                f"- {q} (asked by {company}): {a.rstrip('.')}. Approved by {name} {today}.\n" for q, a in rows)
            write_atomic(ANSWER_BANK, bank)

    def record(text, m):
        lines = ([] if re.search(r"^Answers:", text, re.M) else ["Answers:"]) + [f"- {q}: {a}" for q, a in rows]
        return with_status(text, m, "APPROVED", *lines, f"Answered: {stamp()}")

    edit_review(folder, {"QUESTIONS"}, record)
    return len(rows)


preview_lock = threading.Lock()


def resume_preview(folder):
    """PNG of a job's resume PDF for phone browsers, which cannot show a PDF inside a page.

    Rendered with poppler's pdftoppm (next to the pdflatex in config.md, else on PATH) into os/cache, keyed
    by the PDF's modification time. The job folder and the PDF itself are never touched.
    Returns the PNG path, or None.
    """
    config = read_config()
    if not folder or "/" in folder or "\\" in folder:
        return None
    target = safe_app_path(folder)
    pdf = target / config.get("resume pdf file name", "") if target else None
    if not pdf or not pdf.is_file() or pdf.suffix.lower() != ".pdf":
        return None
    out = PREVIEW_CACHE / f"{folder}-{int(pdf.stat().st_mtime)}.png"
    with preview_lock:
        if out.is_file():
            return out
        pdftoppm = "pdftoppm.exe" if sys.platform == "win32" else "pdftoppm"
        exe = Path(config.get("pdflatex", "")).with_name(pdftoppm) if config.get("pdflatex") else Path()
        if not exe.is_file():
            exe = Path(shutil.which("pdftoppm") or "")
        if not exe.is_file():
            return None
        PREVIEW_CACHE.mkdir(exist_ok=True)
        for old in PREVIEW_CACHE.glob(f"{folder}-*.png"):
            old.unlink(missing_ok=True)
        try:
            subprocess.run([str(exe), "-png", "-r", "160", "-f", "1", "-l", "1", "-singlefile", str(pdf), str(out.with_suffix(""))],
                           capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return None
        return out if out.is_file() else None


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

    def host_ok(self):
        host = self.headers.get("Host", "").lower()
        if host in LOCAL_HOSTS or TAILNET_HOST.match(host):
            return host
        self.send_json(403, {"error": "forbidden"})
        return ""

    def do_GET(self):
        if not self.host_ok():
            return
        path = unquote(urlparse(self.path).path)
        if path == "/":
            self.send_body(200, (OS_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path.lstrip("/") in STATIC and (OS_DIR / path.lstrip("/")).is_file():
            self.send_body(200, (OS_DIR / path.lstrip("/")).read_bytes(), STATIC[path.lstrip("/")])
        elif path == "/api/data":
            self.send_json(200, build_data())
        elif path.startswith("/preview/"):
            png = resume_preview(path[len("/preview/"):])
            if not png:
                self.send_json(404, {"error": "not found"})
                return
            self.send_body(200, png.read_bytes(), "image/png")
        elif path.startswith("/files/"):
            target = safe_app_path(path[len("/files/"):])
            if not target or not target.is_file() or target.suffix.lower() not in CONTENT_TYPES:
                self.send_json(404, {"error": "not found"})
                return
            self.send_body(200, target.read_bytes(), CONTENT_TYPES[target.suffix.lower()])
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):
        # Only accept writes from this dashboard's own page, on this PC or over the tailnet.
        host = self.host_ok()
        if not host:
            return
        origin = self.headers.get("Origin", "").lower()
        if origin not in (f"http://{host}", f"https://{host}"):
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
            if "steps" in changes:
                changes["steps"] = clean_steps(changes["steps"])
            if not url or ("stage" in changes and changes["stage"] not in STAGES + [""]) or changes.get("steps", []) is None:
                self.send_json(400, {"error": "bad override"})
                return
            with overrides_lock:
                data = read_overrides()
                entry = {**data.get(url, {}), **changes}
                entry = {k: v for k, v in entry.items() if k != "updated_at" and v not in ("", None, False, [])}
                if entry:
                    data[url] = {**entry, "updated_at": datetime.now().isoformat(timespec="seconds")}
                else:
                    data.pop(url, None)
                write_overrides(data)
            self.send_json(200, {"ok": True})
        elif path in ("/api/archive-review", "/api/review", "/api/answers"):
            folder = payload.get("folder", "")
            action = "archive" if path == "/api/archive-review" else payload.get("action", "")
            try:
                if path == "/api/answers":
                    answers = payload.get("answers")
                    if not isinstance(answers, list):
                        raise ReviewError("bad answers", 400)
                    answer_questions(folder, answers)
                elif action == "archive":
                    reject_review(folder, "Archived in JobHunt OS")
                elif action == "approve":
                    approve_review(folder)
                elif action == "reject":
                    reject_review(folder, payload.get("reason", ""))
                elif action == "change":
                    request_change(folder, payload.get("request", ""))
                else:
                    raise ReviewError("bad action", 400)
            except ReviewError as e:
                self.send_json(e.code, {"error": str(e)})
                return
            self.send_json(200, {"ok": True})
        elif path == "/api/open-folder":
            target = safe_app_path(payload.get("folder", ""))
            if not payload.get("folder") or not target or not target.is_dir():
                self.send_json(404, {"error": "not found"})
                return
            open_in_file_manager(target)
            self.send_json(200, {"ok": True})
        else:
            self.send_json(404, {"error": "not found"})


def open_in_file_manager(target):
    """Show a folder in Explorer (Windows), Finder (macOS) or the desktop's file manager."""
    if sys.platform == "win32":
        os.startfile(target)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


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
    # A change that was running when the server stopped will never report back.
    for folder, change in read_changes().items():
        if change.get("state") == "running":
            update_change(folder, state="failed", summary="Interrupted because JobHunt OS restarted. Send the change again.",
                          finished=datetime.now().isoformat(timespec="seconds"))
    print(f"JobHunt OS running at {url} (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
