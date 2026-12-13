"""Proxa Manual outreach: the backend for POST/GET /api/manual-outreach (os/server.py wires the routes).

The Windows laptop sends LinkedIn notes it drafted or sent by hand. Each one becomes a row of outreach/linkedin_notes.csv,
so it shows in the existing Leads page "LinkedIn notes" list like any routine row. Rules (AGENTS.md hard rules):
- Append only: old rows of linkedin_notes.csv are never rewritten. A DRAFTED note later reported SENT updates the lead
  state (os/leads.json, the same place the Sent button writes), not the CSV.
- The endpoint only records. It never sends or messages anyone, and runs no routine.
- Text has no em or en dashes (jh.clean). Messages are 300 characters at most.
"""
import csv
import hashlib
import io
import json
import sys
import threading
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import jh  # noqa: E402
import manual_api  # noqa: E402  (token_ok, ensure_token, ManualError, _text, _url, _list)

NOTES_REL = Path("outreach") / "linkedin_notes.csv"
NOTE_COLUMNS = ["Saved", "Company", "Role", "Job URL", "Name", "Title", "Profile URL", "Relation", "Degree", "Message", "Notes"]
LOG_FILE = "manual_outreach.jsonl"
NOTE_MAX = 300
MAX_ITEMS = 100
MAX_BODY_BYTES = 1024 * 1024
STATUSES = ("DRAFTED", "SENT")
SOURCE = "Manual (Windows)"
_lock = threading.Lock()
Err = manual_api.ManualError


def note_key(profile_url, job_url):
    """Same id the dashboard gives each row of linkedin_notes.csv (os/server.py note_key)."""
    key = lambda u: (u or "").strip().lower().split("?")[0].split("#")[0].rstrip("/")
    return "N" + hashlib.sha1((key(profile_url) + "|" + key(job_url)).encode("utf-8")).hexdigest()[:9]


def norm_profile(url):
    u = (url or "").strip().lower().split("?")[0].split("#")[0].rstrip("/")
    for prefix in ("https://www.", "http://www.", "https://", "http://"):
        if u.startswith(prefix):
            return u[len(prefix):]
    return u


def norm_text(value):
    return " ".join((value or "").lower().split())


def parse_sent(value):
    text = (value or "").strip()
    if not text:
        return datetime.now()
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise Err("sent_at must be an ISO date and time, like 2026-12-09T10:15:00-05:00")
    if when.tzinfo is not None:
        when = when.astimezone().replace(tzinfo=None)
    return when


def normalize(raw):
    if not isinstance(raw, dict):
        raise Err("each item must be a JSON object")
    status = manual_api._text(raw.get("status"), "status", 30, True).upper()
    if status not in STATUSES:
        raise Err("status must be DRAFTED or SENT")
    message = manual_api._text(raw.get("message"), "message", 5000, True)
    if len(message) > NOTE_MAX:
        raise Err(f"message is {len(message)} characters, the limit is {NOTE_MAX}")
    linkedin = manual_api._url(raw.get("linkedin_url"), "linkedin_url")
    return {
        "company": manual_api._text(raw.get("company"), "company", 200, True),
        "job_title": manual_api._text(raw.get("job_title"), "job_title", 300),
        "apply_url": manual_api._url(raw.get("apply_url"), "apply_url"),
        "job_ids": [jh.norm_job_id(i) for i in manual_api._list(raw.get("job_ids"), "job_ids", 30, 120) if jh.norm_job_id(i)],
        "contact_name": manual_api._text(raw.get("contact_name"), "contact_name", 200, True),
        "contact_title": manual_api._text(raw.get("contact_title"), "contact_title", 300),
        "linkedin_url": linkedin,
        "message": message,
        "status": status,
        "sent_at": parse_sent(raw.get("sent_at")) if status == "SENT" else None,
        "notes": manual_api._text(raw.get("notes"), "notes", 1000),
    }


def read_notes(root):
    path = Path(root) / NOTES_REL
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def find_existing(rows, item):
    """(row, what matched) for the same person: normalized LinkedIn URL first, else name + company."""
    if item["linkedin_url"]:
        want = norm_profile(item["linkedin_url"])
        for row in rows:
            if want and norm_profile(row.get("Profile URL", "")) == want:
                return row, "linkedin_url"
    name, company = norm_text(item["contact_name"]), norm_text(item["company"])
    for row in rows:
        if norm_text(row.get("Name", "")) == name and norm_text(row.get("Company", "")) == company:
            return row, "contact_name+company"
    return None, ""


def append_row(root, row):
    """Append one row (csv.QUOTE_ALL like the file), writing the header only for a new file. Never rewrites old rows."""
    path = Path(root) / NOTES_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_bytes() if path.is_file() else b""
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
    if not existing.strip():
        w.writerow(NOTE_COLUMNS)
    w.writerow([row[c] for c in NOTE_COLUMNS])
    with open(path, "ab") as f:
        if existing and not existing.endswith(b"\n"):
            f.write(b"\n")
        f.write(buf.getvalue().encode("utf-8"))


def _stamp(when):
    return when.strftime("%Y-%m-%d %H:%M")


def _log(root, item, result):
    line = {"received_at": datetime.now().isoformat(timespec="seconds"), "company": item["company"],
            "contact_name": item["contact_name"], "linkedin_url": item["linkedin_url"], "status": item["status"],
            "result": result}
    with open(Path(root) / LOG_FILE, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def process(root, item, state):
    """Record one item. `state` has get(lid) -> dict and update(lid, **fields): the dashboard's lead state."""
    with _lock:
        rows = read_notes(root)
        row, matched = find_existing(rows, item)
        if row:
            lid = note_key(row.get("Profile URL", ""), row.get("Job URL", ""))
            current = (state.get(lid) or {}).get("status")
            if item["status"] == "SENT" and current != "SENT":
                state.update(lid, status="SENT", msg_sent=_stamp(item["sent_at"]))
                _log(root, item, "updated to SENT")
                return {"ok": True, "duplicate": False, "updated": True, "match": matched,
                        "logged": "existing linkedin_notes.csv row marked SENT"}
            _log(root, item, "duplicate")
            return {"ok": True, "duplicate": True, "match": matched}
        notes = [SOURCE]
        if item["job_ids"]:
            notes.append("job_ids: " + ", ".join(item["job_ids"]))
        if item["notes"]:
            notes.append(item["notes"])
        new = {"Saved": _stamp(datetime.now()), "Company": item["company"], "Role": item["job_title"],
               "Job URL": item["apply_url"], "Name": item["contact_name"], "Title": item["contact_title"],
               "Profile URL": item["linkedin_url"], "Relation": "", "Degree": "", "Message": item["message"],
               "Notes": " | ".join(notes)}
        try:
            append_row(root, new)
            if item["status"] == "SENT":
                state.update(note_key(new["Profile URL"], new["Job URL"]), status="SENT", msg_sent=_stamp(item["sent_at"]))
        except OSError as e:
            raise Err(f"could not write linkedin_notes.csv: {e}", 409)
        _log(root, item, "written")
        return {"ok": True, "duplicate": False, "logged": "linkedin_notes.csv row written"}


def handle_post(root, payload, state):
    """Body of POST /api/manual-outreach (parsed JSON). Returns (http code, JSON answer)."""
    if isinstance(payload, dict) and "items" in payload:
        raws, batch = payload["items"], True
        if not isinstance(raws, list) or not raws:
            return 400, {"ok": False, "error": "items must be a non empty list"}
        if len(raws) > MAX_ITEMS:
            return 400, {"ok": False, "error": f"at most {MAX_ITEMS} items per request"}
    elif isinstance(payload, dict):
        raws, batch = [payload], False
    else:
        return 400, {"ok": False, "error": "the body must be an item object or {\"items\": [...]}"}
    items = []
    for i, raw in enumerate(raws):
        try:
            items.append(normalize(raw))
        except Err as e:
            return e.code, {"ok": False, "error": (f"items[{i}]: " if batch else "") + str(e)}
    results, code = [], 200
    for item in items:
        try:
            results.append(process(root, item, state))
        except Err as e:
            results.append({"ok": False, "error": str(e)})
            code = code if code != 200 else e.code
    if not batch:
        return code, results[0]
    return code, {"ok": code == 200, "results": results}


def list_day(root, day=None):
    day = day or datetime.now().strftime("%Y-%m-%d")
    out = []
    path = Path(root) / LOG_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and str(rec.get("received_at", ""))[:10] == day:
            out.append(rec)
    return out
