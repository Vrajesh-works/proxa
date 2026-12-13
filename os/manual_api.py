"""Proxa Manual: the backend for jobs the candidate applied to by hand on another computer.

A script on the Windows laptop (Aside, resume-only mode) posts each job it applied to to POST /api/manual-applied
(os/server.py wires the route; the logic lives here so it can be tested without a server). Proxa then never applies
to that job again (tools/jh.py find_same_job scans application-manual/) and shows it on the dashboard.

Rules this module keeps (AGENTS.md hard rules):
- tracker.csv rows are written ONLY through `python tools/jh.py log` (a REFUSED answer is final: 409, nothing is forced).
- Nothing here runs a routine, sends email or touches a job site.
- Text it writes has no em or en dashes (jh.clean).
"""
import base64
import binascii
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import jh  # noqa: E402

TOKEN_FILE = Path("profile") / "manual_api_token.txt"
LOG_FILE = "manual_applied.jsonl"
MANUAL_DIR = "application-manual"
MAX_BODY_BYTES = 12 * 1024 * 1024   # the whole request (a batch can carry several PDFs as base64)
MAX_PDF_BYTES = 5 * 1024 * 1024     # one resume PDF, decoded
MAX_FILE_CHARS = 400_000            # one text file in "files"
MAX_JOBS = 100                      # jobs in one batch
STATUSES = ("APPLIED", "LIKED-MANUAL", "SKIPPED")
DEFAULT_SOURCE = "Manual (Windows)"
RESERVED_FILES = {"review.md", "manual.json", "claim.json", "check.json", "applying.lock"}
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,120}$")
_write_lock = threading.Lock()


class ManualError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- token

def token_path(root):
    return Path(root) / TOKEN_FILE


def ensure_token(root):
    """Create profile/manual_api_token.txt (secrets.token_urlsafe(32)) when it does not exist. Never printed or logged."""
    path = token_path(root)
    if path.is_file() and path.read_text(encoding="utf-8").strip():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(secrets.token_urlsafe(32) + "\n")


def token_ok(root, header_value):
    """True only when the X-Proxa-Token header equals the stored token (constant time compare)."""
    try:
        stored = token_path(root).read_text(encoding="utf-8").strip()
    except OSError:
        return False
    given = (header_value or "").strip()
    if not stored or not given:
        return False
    return hmac.compare_digest(given.encode("utf-8"), stored.encode("utf-8"))


# ---------------------------------------------------------------- reading the body

def _text(value, field, limit=500, required=False):
    if value is None:
        value = ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ManualError(f"{field} must be text")
    out = jh.clean(value)[:limit]
    if required and not out:
        raise ManualError(f"{field} is required")
    return out


def _url(value, field, required=False):
    out = _text(value, field, 2000, required)
    if out and not re.match(r"^https?://\S+$", out, re.I):
        raise ManualError(f"{field} must be a full http or https link")
    return out


def _list(value, field, limit=20, item_limit=200):
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise ManualError(f"{field} must be a list")
    out = []
    for item in value[:limit]:
        text = _text(item, field, item_limit)
        if text and text not in out:
            out.append(text)
    return out


def parse_when(value):
    """applied_at as a local naive datetime. ISO text with an offset or Z is converted to this computer's time."""
    text = _text(value, "applied_at", 80, True)
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ManualError("applied_at must be an ISO date and time, like 2026-12-07T09:30:00")
    if when.tzinfo is not None:
        when = when.astimezone().replace(tzinfo=None)
    return when


def normalize(raw):
    """One job object from the request, checked and cleaned. Raises ManualError (400) for a bad body."""
    if not isinstance(raw, dict):
        raise ManualError("each job must be a JSON object")
    status = _text(raw.get("status"), "status", 30, True).upper()
    if status not in STATUSES:
        raise ManualError("status must be one of " + ", ".join(STATUSES))
    job = {
        "company": _text(raw.get("company"), "company", 200, True),
        "company_aliases": _list(raw.get("company_aliases"), "company_aliases"),
        "title": _text(raw.get("title"), "title", 300, True),
        "apply_url": _url(raw.get("apply_url"), "apply_url", True),
        "source_url": _url(raw.get("source_url"), "source_url"),
        "job_ids": [jh.norm_job_id(i) for i in _list(raw.get("job_ids"), "job_ids", 30, 120) if jh.norm_job_id(i)],
        "applied_at": _text(raw.get("applied_at"), "applied_at", 80, True),
        "status": status,
        "source": _text(raw.get("source"), "source", 80) or DEFAULT_SOURCE,
        "location": _text(raw.get("location"), "location", 200),
        "posted": _text(raw.get("posted"), "posted", 80),
        "score": _text(raw.get("score"), "score", 40),
        "fit": _text(raw.get("fit"), "fit", 1000),
        "edits": _text(raw.get("edits"), "edits", 1000),
        "notes": _text(raw.get("notes"), "notes", 2000),
        "confirmation": _text(raw.get("confirmation"), "confirmation", 1000),
        "folder": _text(raw.get("folder"), "folder", 200),  # the laptop's own folder name, kept as information only
    }
    for extra in ("why", "stopped_at", "you_do"):
        job[extra] = _text(raw.get(extra), extra, 500)
    when = parse_when(raw.get("applied_at"))

    pdf = None
    encoded = raw.get("resume_pdf_base64")
    if encoded not in (None, ""):
        if not isinstance(encoded, str):
            raise ManualError("resume_pdf_base64 must be base64 text")
        if len(encoded) > MAX_PDF_BYTES * 4 // 3 + 200:
            raise ManualError("resume_pdf_base64 is larger than 5 MB", 413)
        try:
            pdf = base64.b64decode(re.sub(r"\s+", "", encoded), validate=True)
        except (binascii.Error, ValueError):
            raise ManualError("resume_pdf_base64 is not valid base64")
        if len(pdf) > MAX_PDF_BYTES:
            raise ManualError("the resume PDF is larger than 5 MB", 413)
        if not pdf.startswith(b"%PDF"):
            raise ManualError("resume_pdf_base64 is not a PDF")

    files = {}
    given = raw.get("files")
    if given not in (None, ""):
        if not isinstance(given, dict):
            raise ManualError("files must be an object of name: text")
        for name, content in given.items():
            if (not isinstance(name, str) or not FILE_NAME.match(name) or ".." in name
                    or name.lower() in RESERVED_FILES or name.lower().endswith(".pdf")):
                raise ManualError(f"files: '{str(name)[:60]}' is not an allowed file name")
            if not isinstance(content, str) or len(content) > MAX_FILE_CHARS:
                raise ManualError(f"files: '{name}' must be text of at most {MAX_FILE_CHARS} characters")
            files[name] = content
    return {"job": job, "when": when, "pdf": pdf, "files": files}


# ---------------------------------------------------------------- one job

def _run_jh(root, *args, timeout=90):
    return subprocess.run([sys.executable, str(TOOLS / "jh.py"), "--root", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)


def _stamp(when):
    return when.strftime("%Y-%m-%d %H:%M")


def process_job(root, item):
    """Record one normalized job. Returns the JSON answer; raises ManualError (409 when jh.py refuses)."""
    root = Path(root)
    job, when, pdf, files = item["job"], item["when"], item["pdf"], item["files"]
    p = jh.paths(root)
    status = job["status"]
    with _write_lock:
        # a) already handled? Only an APPLIED job counts for an APPLIED report; a SKIPPED or LIKED-MANUAL report
        #    also counts as repeated when the same status is already logged.
        hits = jh.find_same_job(p, job["company"], job["title"], [job["apply_url"], job["source_url"]],
                                statuses={"APPLIED"} | {status}, aliases=job["company_aliases"], job_ids=job["job_ids"])
        if hits:
            return {"ok": True, "duplicate": True, "match": hits[0]}

        # b) the job folder
        manual_dir = p["manual"]
        manual_dir.mkdir(exist_ok=True)
        base = f"{when:%Y-%m-%d}_{jh.slug_company(job['company'])}_{jh.slug_title(job['title'])}"
        name, n = base, 2
        while (manual_dir / name).exists():
            name, n = f"{base}_{n}", n + 1
        folder = manual_dir / name
        folder.mkdir()
        rel = f"{MANUAL_DIR}/{name}"
        try:
            pdf_name = jh.read_config(p).get("resume pdf file name") or "Resume.pdf"
            pdf_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(pdf_name).name) or "Resume.pdf"
            review = [
                f"Status: {'APPLIED' if status == 'APPLIED' else 'CLOSED'}",
                f"Company: {job['company']}",
                f"Title: {job['title']}",
                f"URL: {job['apply_url']}",
                f"Source: {job['source']}",
                f"Source page: {job['source_url']}",
                f"Match score: {job['score']}",
                f"Fit summary: {job['fit']}",
                f"Edits made: {job['edits']}",
                f"Created: {_stamp(datetime.now())}",
                f"Manual: applied at {job['applied_at']}",
                "",
            ]
            (folder / "review.md").write_text("\n".join(review), encoding="utf-8")
            if pdf:
                (folder / pdf_name).write_bytes(pdf)
            for fname, content in files.items():
                (folder / fname).write_text(content, encoding="utf-8")
            record = {**job, "received_at": datetime.now().isoformat(timespec="seconds"), "files": sorted(files),
                      "has_resume_pdf": bool(pdf)}
            (folder / "manual.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")

            # c) the tracker row, only through jh.py log
            notes = f"applied by hand at {job['applied_at']}." + (f" {job['notes']}" if job["notes"] else "")
            req = {"company": job["company"], "title": job["title"], "url": job["apply_url"], "status": status,
                   "source": job["source"], "posted": job["posted"], "score": job["score"], "fit": job["fit"],
                   "edits": job["edits"], "notes": notes,
                   "confirmation": job["confirmation"] or f"Applied by hand and reported from the Windows laptop at {job['applied_at']}",
                   "folder": rel}
            if pdf:
                req["pdf"] = f"{rel}/{pdf_name}"
            if status == "LIKED-MANUAL":
                req["why"] = job["why"] or "Reported from the Windows laptop as started by hand and not finished"
                req["stopped_at"] = job["stopped_at"] or "Manual application on the Windows laptop"
                req["you_do"] = job["you_do"] or "Finish the application yourself on the job site"
            fd, tmp = tempfile.mkstemp(prefix="manual_log_", suffix=".json")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(req, f, ensure_ascii=False)
                done = _run_jh(root, "log", "--file", tmp)
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            output = ((done.stdout or "") + (done.stderr or "")).strip()
            if done.returncode != 0:
                raise ManualError(output[:1500] or "tools/jh.py log failed", 409 if "REFUSED" in output else 500)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)  # nothing was logged: leave no half made folder that would block the job
            raise

        # d) the day's list for the dashboard
        line = {"received_at": datetime.now().isoformat(timespec="seconds"), "applied_at": job["applied_at"],
                "company": job["company"], "title": job["title"], "apply_url": job["apply_url"],
                "source_url": job["source_url"], "job_ids": job["job_ids"], "status": status, "folder": rel}
        with open(root / LOG_FILE, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    # e) a run note for the dashboard (it never fails the call: the tracker row is already written)
    try:
        _run_jh(root, "note", f"manual applied: {job['company']} - {job['title']} ({job['apply_url']})", timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass
    return {"ok": True, "duplicate": False, "folder": rel}


# ---------------------------------------------------------------- the request

def handle_post(root, payload):
    """Body of POST /api/manual-applied (already parsed JSON). Returns (http code, JSON answer)."""
    if isinstance(payload, dict) and "jobs" in payload:
        jobs, batch = payload["jobs"], True
        if not isinstance(jobs, list) or not jobs:
            return 400, {"ok": False, "error": "jobs must be a non empty list"}
        if len(jobs) > MAX_JOBS:
            return 400, {"ok": False, "error": f"at most {MAX_JOBS} jobs per request"}
    elif isinstance(payload, dict):
        jobs, batch = [payload], False
    else:
        return 400, {"ok": False, "error": "the body must be a job object or {\"jobs\": [...]}"}
    items = []
    for i, raw in enumerate(jobs):
        try:
            items.append(normalize(raw))
        except ManualError as e:
            return e.code, {"ok": False, "error": (f"jobs[{i}]: " if batch else "") + str(e)}
    results, code = [], 200
    for item in items:
        try:
            results.append(process_job(root, item))
        except ManualError as e:
            results.append({"ok": False, "error": str(e), "code": e.code})
            code = code if code != 200 else e.code
    if not batch:
        return (code, results[0]) if code != 200 else (200, results[0])
    return code, {"ok": code == 200, "results": results}


# ---------------------------------------------------------------- reading the list

def _read_lines(root):
    path = Path(root) / LOG_FILE
    out = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def _local_day_time(record):
    """(YYYY-MM-DD, HH:MM) of when the job was applied, in this computer's time; falls back to when it was received."""
    for key in ("applied_at", "received_at"):
        try:
            when = parse_when(record.get(key))
        except ManualError:
            continue
        return when.strftime("%Y-%m-%d"), when.strftime("%H:%M")
    return "", ""


def list_day(root, day=None):
    """The jobs reported for one day (default today), oldest first, each with the day's local 'time'."""
    day = day or datetime.now().strftime("%Y-%m-%d")
    rows = []
    for record in _read_lines(root):
        d, t = _local_day_time(record)
        if d == day:
            rows.append({**record, "time": t})
    rows.sort(key=lambda r: (r.get("time", ""), r.get("received_at", "")))
    return rows


def known_keys(root):
    """Normalized URLs and 'site:id' job ids of every manually reported job, so Leads can hide them."""
    urls, ids = set(), set()
    for record in _read_lines(root):
        for u in (record.get("apply_url"), record.get("source_url")):
            if u:
                urls.add(jh.norm_url(u))
                ids |= jh.job_ids_from_url(u)
        ids |= {jh.norm_job_id(i) for i in record.get("job_ids") or [] if i}
    return urls, ids


def lead_matches(keys, url):
    urls, ids = keys
    if not url:
        return False
    return jh.norm_url(url) in urls or bool(jh.job_ids_from_url(url) & ids)
