#!/usr/bin/env python3
"""Proxa harness: deterministic gates the routines run instead of trusting the model to follow a rule.

Every command prints one first line that starts with OK, TAKEN, BUSY, REFUSED, FAIL or ERROR, then details.
Exit code 0 = OK/PASS, 2 = refused by a gate (TAKEN, BUSY, REFUSED, FAIL), 1 = tool error (bad arguments).

    python tools/jh.py lock acquire|refresh|release      one run at a time (applications/run.lock)
    python tools/jh.py claim --company C --title T --url U [--source S --source-page P]
                                                         claim a job folder; refuses jobs already handled
    python tools/jh.py check-resume <folder> [--no-build]  build the PDF with pdflatex and check every rule
    python tools/jh.py start-apply <folder>              gate before an application form is opened
    python tools/jh.py log --file rows.json              append tracker.csv rows (or one row from flags)
    python tools/jh.py note "text" [--kind issue|site-broken|info]   a run note for the dashboard
    python tools/jh.py audit [--json]                    report bad rows already in tracker.csv (never edits)
    python tools/jh.py prompt-sync                       character counts of the routine prompts

Every command also appends one event to runs.jsonl (the run log the dashboard reads). The run id comes from
applications/run.lock, so callers never pass it. Personal rules come from profile/config.md, never from this
file: "Resume structure" (bullet counts and line patterns) and the "Resume checks" section.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK_STALE_MIN = 10  # run.lock older than this means the run that wrote it is gone. A run waiting for a review keeps it fresh (tools/wait_review.py rewrites it every 20 s)
APPLY_STALE_MIN = 20  # applying.lock older than this means that apply agent is gone, so an apply that was never logged stops blocking its job
SAME_JOB_DAYS = 60  # a job handled this recently is not picked again
TRACKER_STATUSES = ("APPLIED", "LIKED-MANUAL", "SKIPPED", "FAILED CHECK")
FOLDER_ONLY_STATUSES = ("QUESTIONS",)  # outcomes that change review.md but are not tracker rows yet
TRACKER_COLUMNS = ["Run time", "Company", "Title", "URL", "Posted", "Match score", "Status", "Fit summary",
                   "Edits made", "Resume PDF", "Notes"]
# AGENTS.md hard rule 5 as regexes: verb forms only, so nouns like "CPU utilization" stay allowed.
AGENTS_BANNED = (r"spearhead(s|ed|ing)?", r"leverag(e|es|ed|ing)", r"utiliz(e|es|ed|ing)", r"synergiz(e|es|ed|ing)",
                 r"robust(ly|ness)?", r"seamless(ly)?")
FINISH_RE = re.compile(r"^FINISH YOURSELF - Why: .{8,}\. Stopped at: .{3,}\. You do: .{8,}", re.S)
IRREGULAR_VERBS = {"built", "wrote", "ran", "led", "set", "made", "drove", "took", "kept", "rebuilt", "rewrote",
                   "cut", "put", "brought", "found", "sped", "taught", "won", "began", "chose", "shipped"}
BACKEND_LANGUAGES = {
    "Java": r"\bJava\b(?!\s*Script)",
    "Python": r"\bPython\b",
    "C#/.NET": r"C#|(?<![A-Za-z])\.NET\b|\bASP\.NET\b",
    "Node.js": r"\bNode(\.js)?\b|\bExpress(\.js)?\b|\bNestJS\b",
    "Go": r"\bGolang\b|(?<!^)\bGo\b",
    "C++": r"C\+\+",
    "Ruby": r"\bRuby\b|\bRails\b",
    "PHP": r"\bPHP\b|\bLaravel\b",
    "Kotlin": r"\bKotlin\b",
    "Rust": r"\bRust\b",
    "Scala": r"\bScala\b",
}


class Gate(Exception):
    """A refusal: the first word is the verdict (TAKEN, BUSY, REFUSED, FAIL)."""


# ---------------------------------------------------------------- basics

def now():
    return datetime.now()


def stamp(dt=None):
    return (dt or now()).strftime("%Y-%m-%d %H:%M")


def paths(root):
    apps = root / "applications"
    return {
        "root": root,
        "apps": apps,
        "manual": root / "application-manual",  # jobs applied by hand elsewhere, reported through the Proxa Manual API
        "aliases": root / "profile" / "company_aliases.txt",
        "lock": apps / "run.lock",
        "tracker": root / "tracker.csv",
        "events": root / "runs.jsonl",
        "config": root / "profile" / "config.md",
        "template": root / "profile" / "resume_template.tex",
        "agents": root / "AGENTS.md",
    }


def _try_lock(fd):
    """Take an exclusive OS lock on byte 0 of fd without waiting. Raises OSError when another holder has it."""
    os.lseek(fd, 0, os.SEEK_SET)
    if sys.platform == "win32":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd):
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass  # closing the descriptor releases the lock anyway


@contextmanager
def mutex(path, wait=20.0, stale=None):
    """A cross-process lock held with the operating system's own file lock (msvcrt on Windows, flock elsewhere).

    The OS releases it when the holder exits or crashes, so there is no staleness guess and no lock to steal
    or to delete by a process that does not own it. The lock file itself stays on disk and is reused.
    `stale` is accepted for old callers and ignored.
    """
    path = Path(path)
    deadline = time.time() + wait
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    try:
        while True:
            try:
                _try_lock(fd)
                break
            except OSError:
                if time.time() > deadline:
                    raise Gate(f"BUSY could not get {path.name} within {wait:.0f} s")
                time.sleep(0.1)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def read_config(p):
    """'- Key: value' lines of config.md, keys lowercased (the same parse the dashboard uses)."""
    text = read_text(p["config"])
    return {m[1].strip().lower(): m[2].strip() for m in re.finditer(r"^- ([^:\n]+):[ \t]*(.*)$", text, re.M)}


def norm_company(name):
    name = (name or "").lower()
    name = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|technologies|labs)\b\.?", "", name)
    return re.sub(r"[^a-z0-9]", "", name)


def norm_title(title):
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def norm_url(url):
    url = (url or "").strip().lower().split("#", 1)[0].rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", url)


US_STATES = ("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
             "OR PA RI SC SD TN TX UT VT VA WA WV WI WY").split()
_STATE_RE = "|".join(US_STATES)


def title_key(title):
    """norm_title without the parts that only describe where or how the job is done: text in brackets, a trailing
    '- Remote', 'Remote in USA' or ', Boston, MA'. 'Associate Software Engineer (remote USA)' and
    'Associate Software Engineer' are the same job."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title or "")
    t = re.sub(r"\s+[-|:/]\s+(?:remote|hybrid|on-?site|in[- ]office)\b.*$", "", t, flags=re.I)
    t = re.sub(r"\s+(?:remote|hybrid)\s+(?:in|-|,)\s+[A-Za-z][A-Za-z .,]*$", "", t, flags=re.I)
    t = re.sub(r",\s*(?:remote|hybrid)\b.*$", "", t, flags=re.I)
    t = re.sub(r"\s+[-|]\s+[A-Za-z][A-Za-z .]+,\s*(?:%s)\b.*$" % _STATE_RE, "", t)
    t = re.sub(r",\s*[A-Za-z][A-Za-z .]+,\s*(?:%s)\b.*$" % _STATE_RE, "", t)
    t = re.sub(r"\s+[-|]\s+(?:usa|us|united states)\s*$", "", t, flags=re.I)
    return norm_title(t) or norm_title(title)


def job_key(company, title):
    return norm_company(company) + "|" + title_key(title)


_UUID = r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
_ID_PATTERNS = [
    ("li", r"linkedin\.com/(?:comm/)?jobs/view/(?:[^/?#]*?-)?(\d{6,})"),
    ("li", r"linkedin\.com/[^#]*[?&]currentJobId=(\d{6,})"),
    ("icims", r"icims\.com/jobs/(\d+)"),
    ("gh", r"greenhouse\.io/[^#?]*/jobs/(\d+)"),
    ("gh", r"[?&](?:gh_jid|token)=(\d{5,})"),
    ("lever", r"jobs\.lever\.co/[^/]+/" + _UUID),
    ("ashby", r"ashbyhq\.com/[^/]+/" + _UUID),
    ("wd", r"myworkdayjobs\.com/[^#?]*_((?:[A-Za-z]{1,4}-?)?\d{3,}(?:-\d+)?)(?:[/?#]|$)"),
    ("indeed", r"indeed\.com/[^#]*[?&]v?jk=([0-9a-f]{8,})"),
    ("jobright", r"jobright\.ai/jobs/info/([0-9a-f]{8,})"),
    ("sr", r"smartrecruiters\.com/[^/]+/(\d{6,})"),
]


def job_ids_from_url(url):
    """Job ids inside a job URL as 'site:id' strings ('li:4498622403', 'icims:22412', 'gh:5280545007', 'wd:R-12345' ...),
    so the same job matches even when the two URLs differ in tracking parameters, slugs or host."""
    found = set()
    for prefix, pattern in _ID_PATTERNS:
        for m in re.finditer(pattern, (url or "").strip(), re.I):
            found.add(f"{prefix}:{m.group(1).lower()}")
    return found


def norm_job_id(value):
    return re.sub(r"\s+", "", str(value or "")).lower()


# Systems whose job id says which requisition it is (2026-12-07): two postings with ids from the same
# system that differ are different jobs, even at the same company with the same title.
ID_SYSTEMS = {"icims", "li", "gh", "lever", "ashby", "wd", "indeed", "jobright", "sr"}


def different_job_ids(ids_a, ids_b):
    """True when both sides carry an id from the same system (icims, li, gh, lever, ashby, wd) and no id is shared
    in that system, so the two are different requisitions."""
    def by_system(ids):
        out = {}
        for i in ids:
            system, _, rest = norm_job_id(i).partition(":")
            if rest and system in ID_SYSTEMS:
                out.setdefault(system, set()).add(norm_job_id(i))
        return out
    a, b = by_system(ids_a), by_system(ids_b)
    return any(a[s] and b[s] and not (a[s] & b[s]) for s in a.keys() & b.keys())


def alias_groups(p):
    """profile/company_aliases.txt: one line per company known under several names, 'structure health = cotiviti'."""
    groups = []
    path = p.get("aliases")
    for line in (read_text(path) if path else "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        names = {norm_company(x) for x in re.split(r"[=,]", line)} - {""}
        if len(names) > 1:
            groups.append(names)
    return groups


def company_variants(p, company, aliases=()):
    """The normalized names a company goes by: its own, the aliases given, and every name in an alias-file line they appear in."""
    names = {norm_company(c) for c in [company, *(aliases or [])]} - {""}
    groups, changed = alias_groups(p), True
    while changed:
        changed = False
        for g in groups:
            if names & g and not g <= names:
                names |= g
                changed = True
    return names


def day_of(value):
    m = re.search(r"\d{4}-\d{2}-\d{2}", value or "")
    return m.group(0) if m else ""


_tracker_cache = {}


def read_tracker(p):
    """tracker.csv rows, parsed once per file version (a batch log checks every row against all of them)."""
    try:
        st = p["tracker"].stat()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Gate(f"FAIL tracker.csv cannot be read ({e}); close any program that has it open, then retry")
    key = (str(p["tracker"]), st.st_mtime_ns, st.st_size)
    if key not in _tracker_cache:
        try:
            text = p["tracker"].read_text(encoding="utf-8-sig", errors="replace")
        except OSError as e:
            raise Gate(f"FAIL tracker.csv cannot be read ({e}); close any program that has it open, then retry")
        _tracker_cache.clear()
        _tracker_cache[key] = list(csv.DictReader(io.StringIO(text))) if text else []
    return _tracker_cache[key]


def review_fields(folder):
    """'Key: value' header lines of a job folder's review.md (Status, Company, Title, URL ...)."""
    fields = {}
    for line in read_text(Path(folder) / "review.md").splitlines():
        m = re.match(r"^([A-Za-z ]+):\s*(.*)$", line)
        if m and m[1].strip() not in fields:
            fields[m[1].strip()] = m[2].strip()
    return fields


# ---------------------------------------------------------------- run log

def current_run(p):
    m = re.search(r"\brun=(\S+)", read_text(p["lock"]))
    return m.group(1) if m else "manual"


def event(p, etype, **data):
    """Append one line to runs.jsonl. Never fails the caller: the log is for the dashboard, not a gate."""
    record = {"t": now().strftime("%Y-%m-%d %H:%M:%S"), "run": current_run(p), "type": etype}
    record.update({k: v for k, v in data.items() if v not in (None, "", [], {})})
    try:
        with mutex(p["root"] / "runs.jsonl.lock"):
            with open(p["events"], "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except (OSError, Gate) as e:
        # Never fails the caller, but say so: a lost event leaves the dashboard's Runs and Health tabs short.
        print(f"WARNING run log write failed ({kind}): {e}", file=sys.stderr)


def read_events(p):
    out = []
    for line in read_text(p["events"]).splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


# ---------------------------------------------------------------- lock

def lock_time(p):
    text = read_text(p["lock"])
    m = re.search(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", text)
    if m:
        try:
            return datetime.strptime(m.group(0).replace("T", " "), "%Y-%m-%d %H:%M")
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(p["lock"].stat().st_mtime)
    except OSError:
        return None


SWEEP_SOURCES = {  # active job sources a run must sweep (config.md "Job sources"); Jobright and LinkedIn are paused/removed
    "Indeed": ("indeed",),
    "Glassdoor": ("glassdoor",),
    "Handshake": ("handshake",),
    "Google Jobs": ("google",),
    "Other sites": ("built", "simplify", "greenhouse", "ats", "other"),
}


def missing_sweeps(p, run):
    """Sources with no sweep event in this run. Information only: it never blocks anything."""
    seen = [str(e.get("source", "")).lower() for e in read_events(p) if e.get("run") == run and e.get("type") == "sweep"]
    return [name for name, keys in SWEEP_SOURCES.items() if not any(k in src for src in seen for k in keys)]


def cmd_sweep(p, a):
    """Record that a job source was swept (or why not) in this run. Never a gate: it only writes the run log."""
    status = a.status.upper()
    event(p, "sweep", source=clean(a.source), status=status, reason=clean(a.reason), cards=a.cards or None)
    if status in ("BLOCKED", "SKIPPED"):
        event(p, "note", kind="site-broken" if status == "BLOCKED" else "issue",
              text=f"Sweep {status}: {clean(a.source)}. {clean(a.reason)}")
    return f"OK sweep {a.source} {status}"


def cmd_lock(p, a):
    p["apps"].mkdir(exist_ok=True)
    with mutex(p["apps"] / ".lock.mutex"):
        held = lock_time(p) if p["lock"].exists() else None
        fresh = held is not None and now() - held < timedelta(minutes=LOCK_STALE_MIN)
        if a.action == "acquire":
            if fresh:
                raise Gate(f"BUSY another run holds the lock since {stamp(held)} (run {current_run(p)}): stop now")
            run = now().strftime("R%Y%m%d-%H%M-") + secrets.token_hex(2)
            p["lock"].write_text(f"{stamp()} run={run}", encoding="utf-8")
            event(p, "run_start", stale_lock=stamp(held) if held else None)
            return f"OK run {run}"
        if a.action == "refresh":
            mine = getattr(a, "run", "") or ""
            if mine and p["lock"].exists() and current_run(p) != mine:
                raise Gate(f"BUSY run.lock now belongs to run {current_run(p)}, not {mine}: stop now")
            run = current_run(p) if p["lock"].exists() else now().strftime("R%Y%m%d-%H%M-") + secrets.token_hex(2)
            p["lock"].write_text(f"{stamp()} run={run}", encoding="utf-8")
            return f"OK run {run}"
        run = current_run(p)
        missing = missing_sweeps(p, run) if run != "manual" else []  # no lock held (second release): nothing to check
        event(p, "run_end", sweeps_missing=missing)
        if missing:
            event(p, "note", kind="issue",
                  text="Run ended without a logged sweep of: " + ", ".join(missing)
                       + ". Every Applications run should sweep every active job source at least once; "
                         "log each with jh.py sweep (DONE, BLOCKED or SKIPPED plus the reason).")
        try:
            p["lock"].unlink()
        except OSError:
            pass
        if missing:
            return ("OK lock released\nWARNING no sweep logged for: " + ", ".join(missing)
                    + ". Not blocked, but recorded as an issue for the dashboard. Log sweeps with: "
                      "python tools/jh.py sweep --source <site> --status DONE|BLOCKED|SKIPPED --reason \"...\"")
        return "OK lock released"


# ---------------------------------------------------------------- claim

def slug_company(name):
    return re.sub(r"[^A-Za-z0-9]", "", name or "")[:40] or "Company"


def slug_title(title):
    words = re.findall(r"[A-Za-z0-9]+", title or "")
    return "-".join(words)[:60] or "Role"


def folder_identity(folder):
    """(company+title keys, set of URLs, status) of an existing job folder, from claim.json, review.md or its name."""
    try:
        claim = json.loads(read_text(folder / "claim.json") or "{}")
    except json.JSONDecodeError:
        claim = {}
    try:
        manual = json.loads(read_text(folder / "manual.json") or "{}")  # a job applied by hand elsewhere (Proxa Manual API)
    except json.JSONDecodeError:
        manual = {}
    if not isinstance(manual, dict):
        manual = {}
    review = review_fields(folder)
    company = claim.get("company") or review.get("Company", "") or manual.get("company", "")
    title = claim.get("title") or review.get("Title", "") or manual.get("title", "")
    raw_urls = [u for u in (claim.get("url"), claim.get("source_page"), review.get("URL"), review.get("Source page"),
                            manual.get("apply_url"), manual.get("source_url")) if u and isinstance(u, str)]
    if review.get("Jobright ID"):
        raw_urls.append("https://jobright.ai/jobs/info/" + review["Jobright ID"])
    urls = {norm_url(u) for u in raw_urls}
    keys = set()
    if company or title:
        for name in [company, *[a for a in (manual.get("company_aliases") or []) if isinstance(a, str)]]:
            keys.add(job_key(name, title))
    for u in raw_urls:
        keys |= {"id:" + i for i in job_ids_from_url(u)}
    for i in (manual.get("job_ids") or []) + (claim.get("job_ids") or []):
        if isinstance(i, str) and i.strip():
            keys.add("id:" + norm_job_id(i))
    # Folders made before claim.json existed: <date>_<Company>_<Role>.
    rest = re.sub(r"^\d{4}-\d{2}-\d{2}_", "", folder.name)
    keys.add("name:" + re.sub(r"[^a-z0-9]", "", rest.lower()))
    return keys, urls, (review.get("Status") or ("CLAIMED" if claim else "")).upper()


def find_same_job(p, company, title, urls, skip_folder=None, statuses=None, days=None, folders=True,
                  aliases=(), job_ids=()):
    """Tracker rows and job folders (applications/ and application-manual/) that are the same job. Returns a list of
    'where: what' strings. The same job means the same company (or an alias of it, see company_variants) and title
    (see title_key), or the same URL, or the same job id (job_ids_from_url, or the job_ids given)."""
    wanted = {c + "|" + title_key(title) for c in company_variants(p, company, aliases)} or {job_key(company, title)}
    name_key = "name:" + re.sub(r"[^a-z0-9]", "", (slug_company(company) + slug_title(title)).lower())
    raw_urls = [u for u in urls if u]
    urls = {norm_url(u) for u in raw_urls}
    ids = {norm_job_id(i) for i in job_ids if i}
    for u in raw_urls:
        ids |= job_ids_from_url(u)
    wanted_keys = wanted | {name_key} | {"id:" + i for i in ids}
    cutoff = (now() - timedelta(days=days)).strftime("%Y-%m-%d") if days else ""
    hits = []
    for row in read_tracker(p):
        status = (row.get("Status") or "").strip().upper()
        if status == "REFERRAL":
            continue  # rows an older version logged with this status never count as a handled job
        if statuses and status not in statuses:
            continue
        if cutoff and day_of(row.get("Run time")) and day_of(row.get("Run time")) < cutoff:
            continue
        row_url = row.get("URL")
        row_ids = job_ids_from_url(row_url)
        if norm_url(row_url) in urls or (ids and ids & row_ids):
            same = True
        elif different_job_ids(ids, row_ids):
            same = False  # same company and title but another requisition
        else:
            same = job_key(row.get("Company"), row.get("Title")) in wanted
        if same:
            hits.append(f"tracker.csv: {status} {row.get('Run time', '')} {row.get('Company', '')} - {row.get('Title', '')}")
    if folders:
        arch = p["apps"] / "_archive_legacy"
        manual = p.get("manual")
        scan = []
        for root_dir, label in ((p["apps"], "applications"), (arch, "applications"), (manual, "application-manual")):
            if root_dir and Path(root_dir).is_dir():
                scan += [(f, label) for f in sorted(Path(root_dir).iterdir())]
        for folder, label in scan:
            if not folder.is_dir() or folder.name == "_archive_legacy" or (skip_folder and folder.resolve() == Path(skip_folder).resolve()):
                continue
            if cutoff and re.match(r"^\d{4}-\d{2}-\d{2}_", folder.name) and folder.name[:10] < cutoff:
                continue
            keys, furls, fstatus = folder_identity(folder)
            if statuses and fstatus not in statuses:
                continue
            fids = {k[3:] for k in keys if k.startswith("id:")}
            if (urls & furls) or (ids and ids & fids):
                same = True
            elif different_job_ids(ids, fids):
                same = False
            else:
                same = bool(keys & wanted_keys)
            if same:
                hits.append(f"{label}/{folder.name} ({fstatus or 'no review.md'})")
    return hits


def cmd_claim(p, a):
    if not (a.company.strip() and a.title.strip() and a.url.strip()):
        raise SystemExit("ERROR claim needs --company, --title and --url")
    p["apps"].mkdir(exist_ok=True)
    with mutex(p["apps"] / ".claim.mutex"):
        # --candidate-added: a job the candidate added to Leads or the queue may be claimed even when it was
        # logged SKIPPED or LIKED-MANUAL before. Only a job already APPLIED, or one waiting in an open review
        # folder (PENDING, QUESTIONS, APPROVED), blocks the claim.
        # --reapply (2026-12-04): the candidate withdrew an application and asked to apply again. Only an open review
        # folder (PENDING, QUESTIONS, APPROVED) blocks it; the old APPLIED row and folder do not. The new folder
        # gets a reapply.txt marker and a _reapply name, and still needs their APPROVED in the dashboard.
        reapply = bool(getattr(a, "reapply", False))
        hits = find_same_job(p, a.company, a.title, [a.url, a.source_page], days=SAME_JOB_DAYS,
                             statuses=({"PENDING", "QUESTIONS", "APPROVED"} if reapply else
                                       {"APPLIED", "PENDING", "QUESTIONS", "APPROVED"} if getattr(a, "candidate_added", False) else None))
        if hits:
            event(p, "claim_taken", company=a.company, title=a.title, url=a.url, why=hits[0])
            raise Gate("TAKEN same job already handled: pass over it, do not log it again\n" + "\n".join(hits[:5]))
        name = f"{now():%Y-%m-%d}_{slug_company(a.company)}_{slug_title(a.title)}" + ("_reapply" if reapply else "")
        folder = p["apps"] / name
        try:
            folder.mkdir()
        except FileExistsError:
            raise Gate(f"TAKEN applications/{name} already exists")
        claim = {"company": a.company.strip(), "title": a.title.strip(), "url": a.url.strip(),
                 "source": a.source.strip(), "source_page": a.source_page.strip(), "claimed": stamp(),
                 "run": current_run(p)}
        (folder / "claim.json").write_text(json.dumps(claim, indent=1, ensure_ascii=False), encoding="utf-8")
        if reapply:
            (folder / "reapply.txt").write_text("Applied again at the candidate's request after they withdrew the first application (" + stamp() + ").\n", encoding="utf-8")
    event(p, "claim", folder=name, company=a.company, title=a.title, url=a.url, source=a.source)
    return f"OK claimed applications/{name}"


# ---------------------------------------------------------------- resume checks

def strip_comments(tex):
    return re.sub(r"(?<!\\)%[^\n]*", "", tex)


def brace_args(text, pos, n):
    """Read n {...} arguments starting at text[pos:] (whitespace between them allowed). Returns (args, end)."""
    args = []
    i = pos
    for _ in range(n):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text) or text[i] != "{":
            return None, i
        depth, start = 0, i
        while i < len(text):
            c = text[i]
            if c == "\\":
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        args.append(text[start + 1:i])
        i += 1
    return args, i


def commands(text, name, n):
    """Every \\name{..}{..} in text with its n arguments and position."""
    out = []
    for m in re.finditer(r"\\" + name + r"(?![A-Za-z])", text):
        args, end = brace_args(text, m.end(), n)
        if args is not None:
            out.append((m.start(), args))
    return out


def plain(tex):
    """LaTeX bullet text to plain text."""
    s = re.sub(r"\\(begin|end)\{justify\}|\\justifying\b", "", tex)
    s = s.replace("$|$", "|")
    s = re.sub(r"\\mbox\{\}", "", s)
    s = re.sub(r"\\\\", " ", s)
    for _ in range(3):
        s = re.sub(r"\\(textbf|textit|emph|underline|small|texttt)\{([^{}]*)\}", r"\2", s)
    s = re.sub(r"\\([$&%#_])", r"\1", s)
    s = s.replace("~", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def sections(body):
    """{section name: text} of a resume body, split at \\section{...}."""
    out = {}
    parts = re.split(r"\\section\{([^}]*)\}", body)
    for i in range(1, len(parts), 2):
        out[parts[i].strip().lower()] = parts[i + 1]
    return out


def entries(section_text, heading, nargs):
    """[(args, [bullet tex])] for each heading command in a section."""
    found = commands(section_text, heading, nargs)
    out = []
    for i, (pos, args) in enumerate(found):
        end = found[i + 1][0] if i + 1 < len(found) else len(section_text)
        bullets = [b[1][0] for b in commands(section_text[pos:end], "resumeItem", 1)]
        out.append((args, bullets))
    return out


def resume_structure(config_text):
    """Config 'Resume structure' table -> [(company, bullets, [line pattern])] plus (projects, bullets, pattern)."""
    def pattern(text):  # "2,2,1" -> [2, 2, 1]; a table without a Line pattern column -> None (not checked)
        return [int(x) for x in text.replace(" ", "").split(",") if x] if text else None

    rows = []
    for m in re.finditer(r"^\|\s*\d+\s*\|([^|]+)\|\s*(\d+)\s*\|(?:\s*([\d,\s]*\d)\s*\|)?", config_text, re.M):
        rows.append((m[1].strip(), int(m[2]), pattern(m[3])))
    pm = re.search(r"Projects on resume:\s*(\d+),\s*with\s*(\d+)\s*bullets each(?:\s*\(line pattern ([\d,\s]+)\))?",
                   config_text)
    projects = (int(pm[1]), int(pm[2]), pattern(pm[3])) if pm else None
    return rows, projects


def check_settings(cfg):
    """The 'Resume checks' settings in config.md, with defaults that turn a personal rule off when it is missing."""
    def num(key, default):
        m = re.match(r"\s*([\d.]+)", cfg.get(key, ""))
        return float(m[1]) if m else default

    def items(key):
        value = cfg.get(key, "")
        return [] if value.lower() in ("", "none", "off") else [x.strip() for x in value.split(";") if x.strip()]

    bold = re.match(r"\s*(\d+)\s*-\s*(\d+)", cfg.get("bold keywords per bullet", ""))
    return {
        "banned": items("banned resume words"),
        "editable_titles": items("job titles that may change"),
        "max_opening": int(num("max uses of one opening word", 0)),
        "first_bullets_differ": cfg.get("first bullets of the first two jobs start differently", "").lower().startswith("y"),
        "joined_verbs": cfg.get("joined opening verbs", "").lower().startswith("not"),
        "max_bold_same": int(num("max bold uses of one keyword", 0)),
        "bold_range": (int(bold[1]), int(bold[2])) if bold else None,
        "min_skills": int(num("min items per skills line", 0)),
        "no_versions": cfg.get("version numbers in skills", "").lower().startswith("not"),
        "one_backend": cfg.get("one backend language per job", "").lower().startswith("y"),
        "min_fill": num("one-line bullet min fill", 0.0),
    }


def tool_path(cfg, name):
    """pdfinfo/pdftotext: next to the configured pdflatex first (MiKTeX ships them), then the PATH."""
    pdflatex = cfg.get("pdflatex", "").strip().strip('"')
    if pdflatex:
        for cand in (Path(pdflatex).with_name(name + ".exe"), Path(pdflatex).with_name(name)):
            if cand.is_file():
                return str(cand)
    return shutil.which(name) or name


def run(cmd, cwd=None, timeout=120):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, "", str(e)


def pdf_bullets(layout_text):
    """Bullets of a pdftotext -layout page in order: list of their text lines (first line without the bullet)."""
    bullets, current = [], None
    for line in layout_text.splitlines():
        if not line.strip():
            continue
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        # Bullet and continuation indents differ by pdftotext build (0/2 or 2/4), so compare them to each other.
        if indent <= 4 and stripped[:1] in ("\u2022", "\u00b7", "\ufffd", "\u25cf") and len(stripped) > 1:
            current = [stripped[1:].strip()]
            bullet_indent = indent
            bullets.append(current)
        elif current is not None and bullet_indent < indent <= bullet_indent + 4:
            current.append(stripped.strip())
        else:
            current = None
    return bullets


def verbish(word):
    w = word.lower()
    return w.endswith("ed") or w in IRREGULAR_VERBS


def check_resume(p, folder, build=True, hard_only=False):
    """Every rule check for one job folder. Returns (problems, info): problems are (severity, message)."""
    cfg = read_config(p)
    config_text = read_text(p["config"])
    rules = check_settings(cfg)
    pdf_name = cfg.get("resume pdf file name", "Resume.pdf")
    base = pdf_name[:-4] if pdf_name.lower().endswith(".pdf") else pdf_name
    tex_path, pdf_path = folder / "resume.tex", folder / pdf_name
    problems, info = [], {}

    def hard(msg):
        problems.append(("hard", msg))

    def style(msg):
        if not hard_only:
            problems.append(("style", msg))

    tex = read_text(tex_path)
    if not tex:
        hard("resume.tex is missing")
        return problems, info

    _heads = re.findall(r"\\resumeProjectHeading\s*\{\\textbf\{([^}]*)\}", tex)
    if len(_heads) != len(set(h.strip().lower() for h in _heads)):
        hard("two projects have the same heading (" + ", ".join(sorted(set(h for h in _heads if _heads.count(h) > 1))) + "): each project heading must name its own project (copy the real heading from profile/projects.md), not repeat the first one")

    try:
        _pm = read_text(p["root"] / "profile" / "projects.md") if "root" in p else read_text(Path("profile/projects.md"))
        _lib = {}
        for _blk in re.split(r"^## ", _pm, flags=re.M)[1:]:
            _nm = _blk.splitlines()[0].strip().lower()
            _g = re.search(r"GitHub:\s*(\S+)", _blk)
            _lib[_nm] = (_g.group(1).rstrip("/").lower() if _g else "")
        _hs = list(re.finditer(r"\\resumeProjectHeading\s*\{\\textbf\{([^}]*)\}[^\n]*?href\{([^}]*)\}", tex))
        if _hs and not _lib:
            hard("profile/projects.md is missing or lists no projects, so the project headings and GitHub links could not be checked")
        for _h in _hs:
            _n, _u = _h.group(1).strip().lower(), _h.group(2).rstrip("/").lower()
            if _lib and _n not in _lib:
                hard("project heading \"" + _h.group(1) + "\" is not a project in profile/projects.md")
            elif _lib.get(_n) and _lib[_n] != _u:
                hard("project \"" + _h.group(1) + "\" has the GitHub link " + _h.group(2) + " but profile/projects.md says " + _lib[_n])
    except (re.error, IndexError, AttributeError) as e:
        hard(f"the projects library check could not run: {e}")

    if build:
        pdflatex = cfg.get("pdflatex", "").strip().strip('"') or "pdflatex"
        code, out, err = run([pdflatex, "-interaction=nonstopmode", "-no-shell-escape", f"-jobname={base}", "resume.tex"], cwd=folder)
        errors = [ln for ln in out.splitlines() if ln.startswith("!")]
        for ext in (".aux", ".log", ".out"):
            try:
                (folder / (base + ext)).unlink()
            except OSError:
                pass
        if code != 0 or errors:
            hard("pdflatex failed: " + ("; ".join(errors[:3]) or err.strip()[:200] or f"exit {code}"))

    # ---- the PDF itself (hard: these are the truth and signature rules)
    if not pdf_path.is_file():
        hard(f"{pdf_name} is missing")
        layout = ""
    else:
        if tex_path.stat().st_mtime > pdf_path.stat().st_mtime + 1:
            hard(f"{pdf_name} is older than resume.tex: rebuild it with pdflatex")
        code, out, err = run([tool_path(cfg, "pdfinfo"), str(pdf_path)])
        meta = {m[1].strip(): m[2].strip() for m in re.finditer(r"^([A-Za-z ]+):[ \t]*([^\r\n]*)", out, re.M)}
        info["pages"] = meta.get("Pages", "?")
        if code != 0:
            hard("pdfinfo could not read the PDF: " + (err.strip()[:200] or f"exit {code}"))
        else:
            if meta.get("Pages") != "1":
                hard(f"PDF has {meta.get('Pages', '?')} pages, must be exactly 1")
            producer = cfg.get("expected pdf producer", "").strip()
            if producer and not meta.get("Producer", "").startswith(producer):
                hard(f"PDF Producer is '{meta.get('Producer', '')}', expected '{producer}' (build with pdflatex only)")
            if meta.get("Author"):
                hard(f"PDF Author must be empty, is '{meta['Author']}'")
            for field in ("Title", "Subject", "Keywords", "Creator"):
                if re.search(r"claude|anthropic|gpt|openai|generated|\bAI\b", meta.get(field, ""), re.I):
                    hard(f"PDF {field} mentions how it was made: '{meta[field]}'")
        code, layout, err = run([tool_path(cfg, "pdftotext"), "-layout", "-enc", "UTF-8", str(pdf_path), "-"])
        if code != 0:
            layout = ""
            style("pdftotext could not read the PDF, line patterns not checked")

    body_full = tex.split("\\begin{document}", 1)[-1]
    body = strip_comments(body_full)
    # How it was made can only leak through comments or PDF metadata; bullets may name AI tools as real work.
    comments = " ".join(re.findall(r"(?<!\\)%([^\n]*)", tex))
    meta_cmds = " ".join(args[0] for cmd in ("hypersetup", "pdfinfo") for _, args in commands(tex, cmd, 1))
    if re.search(r"claude|anthropic|chatgpt|openai|generated|written by ai|\bAI\b", comments + " " + meta_cmds, re.I):
        hard("a resume.tex comment or PDF metadata says how it was made (a tool, AI or 'generated'); remove it")

    # ---- fixed facts from the template (hard)
    template = strip_comments(read_text(p["template"]).split("\\begin{document}", 1)[-1])
    if not template:
        hard("profile/resume_template.tex is missing")
    t_secs, r_secs = sections(template), sections(body)
    head_t = template.split("\\section", 1)[0]
    head_r = body.split("\\section", 1)[0]
    mail_override = ""
    try:
        mail_override = (folder / "email_override.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    for fact in re.findall(r"\\href\{([^}]*)\}", head_t) + re.findall(r"\d{3}-\d{3}-\d{4}", head_t):
        if mail_override and fact.startswith("mailto:"):
            fact = "mailto:" + mail_override  # the candidate chose another application email for this job (email_override.txt)
        if fact not in head_r:
            hard(f"contact detail from the template is missing or changed in the heading: {fact}")
    name = re.search(r"\\scshape\s+([^}]+)\}", head_t)
    if name and name[1].strip() not in head_r:
        hard(f"name in the heading changed (template: {name[1].strip()})")

    t_edu = [a for a, _ in entries(t_secs.get("education", ""), "resumeSubheading", 4)]
    r_edu = [a for a, _ in entries(r_secs.get("education", ""), "resumeSubheading", 4)]
    if [list(map(str.strip, x)) for x in t_edu] != [list(map(str.strip, x)) for x in r_edu]:
        hard("education differs from resume_template.tex (school, location, degree or dates)")

    t_exp = entries(t_secs.get("experience", ""), "resumeSubheading", 4)
    r_exp = entries(r_secs.get("experience", ""), "resumeSubheading", 4)
    editable = {}
    for item in rules["editable_titles"]:
        m = re.match(r'(.+?)\s*\(must end with "([^"]+)"\)', item)
        editable[norm_company(m[1] if m else item)] = m[2] if m else ""
    if len(t_exp) != len(r_exp):
        hard(f"experience has {len(r_exp)} jobs, the template has {len(t_exp)}")
    for (t_args, _), (r_args, _) in zip(t_exp, r_exp):
        t_title, t_dates, t_company, t_loc = [x.strip() for x in t_args]
        r_title, r_dates, r_company, r_loc = [x.strip() for x in r_args]
        if r_company != t_company:
            hard(f"company '{r_company}' should be '{t_company}' (order and names come from the template)")
            continue
        if r_dates != t_dates:
            hard(f"{t_company} dates '{r_dates}' should be '{t_dates}'")
        if r_loc != t_loc:
            hard(f"{t_company} location '{r_loc}' should be '{t_loc}'")
        if r_title != t_title:
            key = norm_company(t_company)
            if key not in editable:
                hard(f"{t_company} title '{r_title}' must stay '{t_title}'")
            elif editable[key] and not r_title.endswith(editable[key]):
                hard(f"{t_company} title '{r_title}' must end with '{editable[key]}'")

    # ---- writing rules on all text (hard: AGENTS.md hard rule 5)
    body_no_href = re.sub(r"\\href\{[^}]*\}\{([^}]*)\}", r"\1", body)
    text_plain = plain(body_no_href)
    if re.search(r"[\u2013\u2014]", body) or re.search(r"(?<!-)--(?!-)|---", body_no_href):
        hard("em or en dash found (also LaTeX -- or ---): use a plain '-' or rewrite")
    for word in AGENTS_BANNED:
        found = sorted(set(m.group(0).lower() for m in re.finditer(r"\b" + word + r"\b", text_plain, re.I)))
        if found:
            hard(f"banned word: {', '.join(found)}")

    # ---- bullets: counts and personal style rules
    structure, projects = resume_structure(config_text)
    groups = []  # (label, [bullet tex], expected line pattern)
    for i, (args, bullets) in enumerate(r_exp):
        company = args[2].strip()
        row = next((r for r in structure if norm_company(r[0]) == norm_company(company)), None)
        if row:
            if len(bullets) != row[1]:
                hard(f"{company} has {len(bullets)} bullets, config locks it at {row[1]}")
            groups.append((company, bullets, row[2]))
        else:
            groups.append((company, bullets, None))
    proj = entries(r_secs.get("projects", ""), "resumeProjectHeading", 2)
    if projects:
        if len(proj) != projects[0]:
            hard(f"{len(proj)} projects, config locks it at {projects[0]}")
        for args, bullets in proj:
            label = plain(args[0]).split("|")[0].strip() or "project"
            if len(bullets) != projects[1]:
                hard(f"project {label} has {len(bullets)} bullets, config locks it at {projects[1]}")
            groups.append(("project " + label, bullets, projects[2]))

    all_bullets = [(label, j + 1, b) for label, bullets, _ in groups for j, b in enumerate(bullets)]
    info["bullets"] = len(all_bullets)
    openings = {}
    bold_uses = {}
    for label, n, raw in all_bullets:
        text = plain(raw)
        if not text:
            hard(f"{label} bullet {n} is empty")
            continue
        words = re.findall(r"[A-Za-z][A-Za-z+#.-]*", text)
        first = words[0] if words else ""
        openings.setdefault(first.lower(), []).append(f"{label} {n}")
        for word in rules["banned"]:
            pattern = r"(?<![\w.])" + re.escape(word) + r"(?![\w])"
            if re.search(pattern, text, re.I):
                style(f"{label} bullet {n} uses '{word}' (banned in config.md Resume checks)")
        if rules["joined_verbs"]:
            m = re.match(r"^([A-Za-z]+)(?:,\s+[A-Za-z]+)*,?\s+and\s+([A-Za-z]+)\b", text) or \
                re.match(r"^([A-Za-z]+),\s+([A-Za-z]+)\b", text)
            if m and verbish(m[1]) and verbish(m[2]):
                style(f"{label} bullet {n} opens with two verbs ('{m.group(0)}'): use one")
        bolds = [plain(b).lower() for _, (b,) in commands(raw, "textbf", 1)]
        for b in bolds:
            bold_uses.setdefault(b, []).append(f"{label} {n}")
        if rules["bold_range"]:
            lo, hi = rules["bold_range"]
            if not lo <= len(bolds) <= hi:
                style(f"{label} bullet {n} has {len(bolds)} bold keywords, config wants {lo}-{hi}")
    if rules["max_opening"]:
        for word, where in openings.items():
            if word and len(where) > rules["max_opening"]:
                style(f"'{word.capitalize()}' opens {len(where)} bullets (max {rules['max_opening']}): {', '.join(where)}")
    if rules["first_bullets_differ"] and len(groups) >= 2 and groups[0][1] and groups[1][1]:
        a1 = (re.findall(r"[A-Za-z]+", plain(groups[0][1][0])) or [""])[0].lower()
        a2 = (re.findall(r"[A-Za-z]+", plain(groups[1][1][0])) or [""])[0].lower()
        if a1 and a1 == a2:
            style(f"first bullets of {groups[0][0]} and {groups[1][0]} both open with '{a1.capitalize()}'")
    if rules["max_bold_same"]:
        for word, where in bold_uses.items():
            if len(where) > rules["max_bold_same"]:
                style(f"'{word}' is bold {len(where)} times (max {rules['max_bold_same']}): {', '.join(where)}")
    if rules["one_backend"]:
        for label, bullets, _ in groups:
            if label.startswith("project "):
                continue
            text = " ".join(plain(b) for b in bullets)
            langs = [lang for lang, rx in BACKEND_LANGUAGES.items() if re.search(rx, text)]
            if len(langs) > 1:
                style(f"{label} mixes backend languages: {', '.join(langs)} (one per job)")

    # ---- technical skills
    skills = r_secs.get("technical skills", "")
    for m in re.finditer(r"\\textbf\{([^}]*)\}\s*\{:\}\s*", skills):
        args, _ = brace_args(skills, m.end(), 1)
        heading = plain(m[1])
        items_ = [plain(x) for x in re.split(r",\s*", args[0] if args else "") if plain(x)]
        if rules["min_skills"] and len(items_) < rules["min_skills"]:
            style(f"Technical Skills '{heading}' lists {len(items_)} items, needs at least {rules['min_skills']}")
        if rules["no_versions"]:
            for it in items_:
                if re.search(r"[A-Za-z]\s+\d+(\.\d+)*$", it):
                    style(f"Technical Skills '{heading}' has a version number: '{it}'")

    # ---- line patterns in the built PDF
    if layout:
        pdf_b = pdf_bullets(layout)
        expected = [(label, j + 1, pat[j] if pat and j < len(pat) else None)
                    for label, bullets, pat in groups for j in range(len(bullets))]
        if len(pdf_b) != len(expected):
            style(f"found {len(pdf_b)} bullets in the PDF text but {len(expected)} in resume.tex; line patterns not checked")
        else:
            full = max((len(b[0]) for b, (_, _, want) in zip(pdf_b, expected) if want == 2 and len(b) == 2), default=0)
            for lines, (label, n, want) in zip(pdf_b, expected):
                if want and len(lines) != want:
                    style(f"{label} bullet {n} takes {len(lines)} lines in the PDF, the pattern wants {want}")
                elif want == 1 and full and rules["min_fill"] and len(lines[0]) / full < rules["min_fill"]:
                    style(f"{label} bullet {n} fills {len(lines[0]) / full:.1%} of the line, needs {rules['min_fill']:.0%}")
    return problems, info


def format_problems(problems):
    return "\n".join(f"{i}. [{sev}] {msg}" for i, (sev, msg) in enumerate(problems, 1))


def resolve_folder(p, value):
    folder = Path(value)
    if not folder.is_absolute():
        folder = (p["root"] / value) if (p["root"] / value).is_dir() else (p["apps"] / value)
    if not folder.is_dir():
        raise SystemExit(f"ERROR no job folder {value}")
    return folder


def cmd_check_resume(p, a):
    folder = resolve_folder(p, a.folder)
    problems, info = check_resume(p, folder, build=not a.no_build)
    result = "PASS" if not problems else "FAIL"
    record = {"when": stamp(), "result": result, "problems": [{"severity": s, "message": m} for s, m in problems]}
    (folder / "check.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    event(p, "check_resume", folder=folder.name, result=result, problems=[m for _, m in problems][:20])
    if problems:
        raise Gate(f"FAIL {len(problems)} problem(s): fix resume.tex and run this again\n" + format_problems(problems))
    return f"OK PASS {info.get('bullets', 0)} bullets, {info.get('pages', '?')} page"


# ---------------------------------------------------------------- start-apply

def cmd_batch_approve(p, a):
    """Overnight batch (candidate instruction): approve a PENDING resume without waiting for the candidate, only inside the window written in
    config.md ('Overnight auto apply until: <date time>') and only for a job claimed with source 'Overnight batch' whose resume passes every check."""
    cfg = read_config(p)
    until = cfg.get("overnight auto apply until", "")
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})", until)
    if not m:
        raise Gate("REFUSED no overnight auto apply window is set in config.md")
    end = datetime.strptime(m[1] + " " + m[2], "%Y-%m-%d %H:%M")
    if datetime.now() >= end:
        raise Gate("REFUSED the overnight auto apply window ended " + m[1] + " " + m[2] + ": the candidate must approve resumes again")
    folder = resolve_folder(p, a.folder)
    try:
        claim = json.loads(read_text(folder / "claim.json") or "{}")
    except json.JSONDecodeError:
        claim = {}
    if "overnight batch" not in (claim.get("source", "") + " " + read_text(folder / "review.md")[:800]).lower():
        raise Gate("REFUSED this job was not claimed with source 'Overnight batch'")
    review = review_fields(folder)
    if review.get("Status", "").upper() != "PENDING":
        raise Gate("REFUSED review.md Status is " + (review.get("Status", "") or "missing") + ", not PENDING")
    problems, _ = check_resume(p, folder, build=False, hard_only=False)
    if problems:
        raise Gate("REFUSED the resume does not pass every check\n" + format_problems(problems))
    if not set_review_status(folder, "APPROVED"):
        raise Gate("REFUSED could not set the status")
    with mutex(folder / ".review.mutex"):
        text = read_text(folder / "review.md").rstrip("\n") + f"\nApproved: {stamp()} by the candidate's overnight batch instruction (config.md, until {m[1]} {m[2]})\n"
        (folder / "review.md").write_text(text, encoding="utf-8", newline="")
    event(p, "batch_approve", folder=folder.name)
    return "OK approved by the overnight batch instruction: " + folder.name


def cmd_start_apply(p, a):
    folder = resolve_folder(p, a.folder)
    cfg = read_config(p)
    review = review_fields(folder)
    status = review.get("Status", "").upper()
    review_on = cfg.get("resume review before applying", "").lower().startswith("y")
    company, title, url = review.get("Company", ""), review.get("Title", ""), review.get("URL", "")
    if not company:
        try:
            claim = json.loads(read_text(folder / "claim.json") or "{}")
        except json.JSONDecodeError:
            claim = {}
        company, title, url = claim.get("company", ""), claim.get("title", ""), claim.get("url", "")

    def refuse(why):
        event(p, "apply_refused", folder=folder.name, why=why)
        raise Gate("REFUSED " + why)

    if review_on and status != "APPROVED":
        refuse(f"review.md Status is {status or 'missing'}: only a resume the candidate set to APPROVED is applied")
    try:
        changes = json.loads(read_text(p["root"] / "os" / "changes.json") or "{}")
    except json.JSONDecodeError:
        refuse("os/changes.json is not valid JSON, so it cannot be checked for a running resume change; ask the candidate to fix or delete it")
    if isinstance(changes, dict) and (changes.get(folder.name) or {}).get("state") == "running":
        refuse("a resume change is currently running in the Proxa dashboard; wait for it to finish")
    hits = [] if (folder / "reapply.txt").exists() else find_same_job(p, company, title, [url, review.get("Source page", "")], skip_folder=folder,
                         statuses={"APPLIED"})
    if hits:
        refuse("already applied: " + hits[0] + "\nSet this folder's review.md to CLOSED with jh.py log (status SKIPPED, 'Already applied').")
    problems, _ = check_resume(p, folder, build=False, hard_only=True)
    if problems:
        refuse("the resume breaks a hard rule; do not submit it\n" + format_problems(problems))
    with mutex(folder / ".apply.mutex"):
        lock = folder / "applying.lock"
        if lock.exists():
            age = (time.time() - lock.stat().st_mtime) / 60
            if age < APPLY_STALE_MIN:
                refuse(f"another agent started applying {age:.0f} min ago ({read_text(lock).strip()})")
        lock.write_text(f"{stamp()} run={current_run(p)}", encoding="utf-8")
    event(p, "apply_start", folder=folder.name, company=company, title=title)
    return f"OK apply {company} - {title}: go ahead. Finish with jh.py log (it releases the apply lock)."


# ---------------------------------------------------------------- log

def clean(value):
    s = str(value if value is not None else "")
    s = s.replace("\u2014", "-").replace("\u2013", "-")
    return re.sub(r"\s*[\r\n]+\s*", " ", s).strip()


def build_row(p, r):
    """Validate one log request and return (tracker row or None, folder or None, warnings). Raises Gate."""
    r = {k.replace("-", "_").lower(): v for k, v in r.items()}
    status = clean(r.get("status")).upper()
    company, title, url = clean(r.get("company")), clean(r.get("title")), clean(r.get("url"))
    missing = [k for k, v in (("company", company), ("title", title), ("url", url), ("status", status)) if not v]
    if missing:
        raise Gate("REFUSED missing " + ", ".join(missing))
    if status not in TRACKER_STATUSES + FOLDER_ONLY_STATUSES:
        raise Gate(f"REFUSED status '{status}' is not one of {', '.join(TRACKER_STATUSES + FOLDER_ONLY_STATUSES)}")
    source = clean(r.get("source"))
    notes = clean(r.get("notes"))
    folder = resolve_folder(p, clean(r["folder"])) if clean(r.get("folder")) else None
    warnings = []

    if status == "LIKED-MANUAL":
        why, stopped, you_do = clean(r.get("why")), clean(r.get("stopped_at")), clean(r.get("you_do"))
        if why or stopped or you_do:
            if len(why) < 8 or len(stopped) < 3 or len(you_do) < 8:
                raise Gate("REFUSED LIKED-MANUAL needs why (the exact blocker or question), stopped_at and you_do")
            lead = f"FINISH YOURSELF - Why: {why.rstrip('.')}. Stopped at: {stopped.rstrip('.')}. You do: {you_do.rstrip('.')}."
            notes = lead + (f" Found on {source}." if source else "") + (f" {notes}" if notes else "")
        elif not FINISH_RE.match(notes):
            raise Gate("REFUSED LIKED-MANUAL needs why, stopped_at and you_do (or Notes in the exact "
                       "'FINISH YOURSELF - Why: ... Stopped at: ... You do: ...' form)")
    elif status != "QUESTIONS":
        if not source and not re.match(r"^[A-Z][\w .]{1,30}:", notes):
            raise Gate("REFUSED give source (the job site the job came from); Notes start with it")
        if source and not notes.lower().startswith(source.lower() + ":"):
            notes = f"{source}: {notes}" if notes else f"{source}:"

    pdf = clean(r.get("pdf") or r.get("resume_pdf"))
    if status == "APPLIED":
        # A job applied by hand elsewhere (folder under application-manual/ with manual.json) may have no resume PDF.
        manual = bool(folder and (folder / "manual.json").is_file())
        if not pdf and folder:
            cfg = read_config(p)
            candidate = folder / cfg.get("resume pdf file name", "Resume.pdf")
            if candidate.is_file() or not manual:
                pdf = str(candidate.resolve().relative_to(Path(p["root"]).resolve()))
        if (pdf or not manual) and (not pdf or not (p["root"] / pdf).is_file()):
            raise Gate(f"REFUSED APPLIED needs the uploaded resume PDF (pdf or folder); not found: {pdf or '(none)'}")
        if len(clean(r.get("confirmation"))) < 10:
            raise Gate("REFUSED APPLIED needs confirmation: the confirmation page text you saw after submitting")
        # The same call repeated (a retry after a timeout) must not write a second row (2026-11-24 KeyLogic).
        recent = (now() - timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M")
        if any(row.get("Status") == "APPLIED" and norm_url(row.get("URL")) == norm_url(url)
               and (row.get("Run time") or "") >= recent for row in read_tracker(p)):
            return None, None, ["not logged again: this APPLIED row was logged in the last hour"]
        hits = find_same_job(p, company, title, [url], statuses={"APPLIED"}, folders=False)
        if hits:
            warnings.append("POSSIBLE DUPLICATE: " + hits[0])
            notes += f" POSSIBLE DUPLICATE of {hits[0][len('tracker.csv: '):]}"
    if status == "SKIPPED" and not folder:
        if find_same_job(p, company, title, [url], statuses={status}, days=SAME_JOB_DAYS, folders=False):
            return None, None, [f"not logged again: {status} row already in tracker.csv"]

    if status in FOLDER_ONLY_STATUSES:
        return None, folder, warnings
    row = {
        "Run time": stamp(), "Company": company, "Title": title, "URL": url, "Posted": clean(r.get("posted")),
        "Match score": clean(r.get("score") or r.get("match_score")), "Status": status,
        "Fit summary": clean(r.get("fit") or r.get("fit_summary")),
        "Edits made": clean(r.get("edits") or r.get("edits_made")), "Resume PDF": pdf, "Notes": notes,
    }
    return row, folder, warnings


def set_review_status(folder, new):
    review = folder / "review.md"
    with mutex(folder / ".review.mutex"):
        text = read_text(review)
        if not text:
            return False
        text2, n = re.subn(r"(?m)^Status:.*$", f"Status: {new}", text, count=1)
        if n:
            tmp = review.with_name(f"review.md.tmp.{secrets.token_hex(4)}")
            tmp.write_text(text2, encoding="utf-8", newline="")
            os.replace(tmp, review)
        return bool(n)


def _append_rows_unlocked(p, rows):
    path = p["tracker"]
    existing = path.read_bytes() if path.exists() else b""
    newline = "\r\n" if b"\r\n" in existing[:4096] or not existing else "\n"
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator=newline)
    if not existing:
        w.writerow(TRACKER_COLUMNS)
    for row in rows:
        w.writerow([row[c] for c in TRACKER_COLUMNS])
    with open(path, "ab") as f:
        if existing and not existing.endswith(b"\n"):
            f.write(newline.encode())
        f.write(buf.getvalue().encode("utf-8"))


def append_rows(p, rows):
    with mutex(p["root"] / "tracker.csv.lock"):
        _append_rows_unlocked(p, rows)


def cmd_log(p, a):
    if a.file:
        if not Path(a.file).is_file():
            raise SystemExit(f"ERROR {a.file} not found")
        try:
            data = json.loads(read_text(a.file))
        except json.JSONDecodeError as e:
            raise SystemExit(f"ERROR {a.file} is not valid JSON: {e}")
        requests = data if isinstance(data, list) else [data]
    else:
        requests = [{k: v for k, v in vars(a).items() if k in (
            "company", "title", "url", "status", "source", "posted", "score", "fit", "edits", "pdf", "notes",
            "why", "stopped_at", "you_do", "folder", "confirmation") and v}]
    rows, done, lines, refused = [], [], [], 0
    with mutex(p["root"] / "tracker.csv.lock"):
        for i, req in enumerate(requests, 1):
            label = f"{req.get('company', '?')} - {req.get('title', '?')}"
            try:
                row, folder, warnings = build_row(p, req)
            except Gate as g:
                refused += 1
                lines.append(f"{i}. REFUSED {label}: {str(g)[len('REFUSED '):]}")
                event(p, "log_refused", company=req.get("company"), title=req.get("title"), why=str(g))
                continue
            if row is None and folder is None:
                lines.append(f"{i}. OK {label}: " + "; ".join(warnings))
                continue
            if row:
                rows.append(row)
            done.append((i, req, row, folder, warnings))
        if rows:
            _append_rows_unlocked(p, rows)
    for i, req, row, folder, warnings in done:
        status = (row or {}).get("Status") or clean(req.get("status")).upper()
        label = f"{req.get('company')} - {req.get('title')}"
        review_status = {"APPLIED": "APPLIED", "QUESTIONS": "QUESTIONS"}.get(status, "CLOSED")
        changed = set_review_status(folder, review_status) if folder else False
        if folder:
            try:
                (folder / "applying.lock").unlink()
            except OSError:
                pass
        event(p, "logged", status=status, company=req.get("company"), title=req.get("title"), url=req.get("url"),
              folder=folder.name if folder else None, source=req.get("source"),
              confirmation=clean(req.get("confirmation"))[:300] if status == "APPLIED" else None,
              warnings=warnings)
        if folder and not changed:
            warnings = [*warnings, "WARNING review.md Status was not changed (file unreadable or no Status line): fix it by hand"]
        extra = (f"; review.md Status {review_status}" if changed else "") + (f"; {'; '.join(warnings)}" if warnings else "")
        lines.append(f"{i}. OK {status} {label}{extra}")
    lines.sort(key=lambda s: int(s.split(".", 1)[0]))
    head = f"{'OK' if not refused else 'REFUSED'} logged {len(rows)} row(s), refused {refused}"
    if refused:
        written = f" The {len(rows)} logged row(s) are already written: do not log them again." if rows else ""
        raise Gate(head + "." + written + " Fix only the refused rows and log just those again.\n" + "\n".join(lines))
    return head + ("\n" + "\n".join(lines) if lines else "")


# ---------------------------------------------------------------- note, audit, prompt-sync

def cmd_note(p, a):
    event(p, "note", kind=a.kind, text=clean(a.text))
    return "OK noted"


def audit(p):
    """Problems in rows already in tracker.csv. Report only: the log is append-only."""
    rows = read_tracker(p)
    issues = {"extra_columns": [], "bad_run_time": [], "bad_status": [], "finish_notes": [], "applied_no_pdf": [],
              "duplicates": []}
    seen = {}
    for n, row in enumerate(rows, 1):
        label = f"row {n}: {row.get('Run time', '')} {row.get('Company', '')} - {row.get('Title', '')}"
        status = (row.get("Status") or "").strip().upper()
        if row.get(None):
            issues["extra_columns"].append(label)
        if not re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", row.get("Run time") or ""):
            issues["bad_run_time"].append(label)
        if status not in TRACKER_STATUSES:
            issues["bad_status"].append(label + f" ({status})")
        if status == "LIKED-MANUAL" and not FINISH_RE.match(row.get("Notes") or ""):
            issues["finish_notes"].append(label)
        if status == "APPLIED":
            pdf = row.get("Resume PDF") or ""
            if not pdf.lower().endswith(".pdf") and not (row.get("Notes") or "").startswith("Manual"):
                issues["applied_no_pdf"].append(label)
            k = job_key(row.get("Company"), row.get("Title"))
            if k in seen:
                issues["duplicates"].append(label + f", first applied {seen[k]}")
            else:
                seen[k] = row.get("Run time", "")
    return {"rows": len(rows), "issues": issues}


def cmd_audit(p, a):
    result = audit(p)
    if a.json:
        return json.dumps(result, indent=1)
    names = {"extra_columns": "rows with more than 11 columns (a value split into two, later columns shifted)",
             "bad_run_time": "Run time not YYYY-MM-DD HH:MM", "bad_status": "unknown Status",
             "finish_notes": "Finish yourself rows without the FINISH YOURSELF - Why/Stopped at/You do notes",
             "applied_no_pdf": "APPLIED rows without a resume PDF (columns may be shifted)",
             "duplicates": "APPLIED twice (same company and title)"}
    out = [f"OK {result['rows']} rows checked (report only, tracker.csv is append-only)"]
    for key, items in result["issues"].items():
        out.append(f"{names[key]}: {len(items)}")
        out += ["  " + x for x in items[-5:]]
    return "\n".join(out)


def cmd_prompt_sync(p, a):
    out = ["OK paste these files into their routines; counts are Python len() of the file text"]
    for f in sorted((p["root"] / "prompts").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        out.append(f"{f.name}: {len(text)} chars, sha256 {hashlib.sha256(text.encode()).hexdigest()[:12]}")
    return "\n".join(out)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default="", help="Proxa folder (tests only)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("lock")
    s.add_argument("action", choices=("acquire", "refresh", "release"))
    s.add_argument("--run", default="", help="refresh only: the run id from acquire; refuses when the lock is another run's")

    s = sub.add_parser("claim")
    s.add_argument("--candidate-added", action="store_true", help="a job the candidate added: take it even if it was logged SKIPPED before")
    s.add_argument("--reapply", action="store_true", help="the candidate withdrew an applied job and asked to apply again: new _reapply folder, still needs their APPROVED")
    s.add_argument("--company", required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--url", required=True)
    s.add_argument("--source", default="")
    s.add_argument("--source-page", default="")

    s = sub.add_parser("check-resume")
    s.add_argument("folder")
    s.add_argument("--no-build", action="store_true", help="check the existing PDF without rebuilding it")

    s = sub.add_parser("start-apply")
    s.add_argument("folder")

    s = sub.add_parser("batch-approve")
    s.add_argument("folder")

    s = sub.add_parser("log")
    s.add_argument("--file", help="JSON file with one row object or a list of them")
    for name in ("company", "title", "url", "status", "source", "posted", "score", "fit", "edits", "pdf", "notes",
                 "why", "stopped-at", "you-do", "folder", "confirmation"):
        s.add_argument("--" + name, default="")

    s = sub.add_parser("note")
    s.add_argument("text")
    s.add_argument("--kind", default="info", choices=("info", "issue", "site-broken"))

    s = sub.add_parser("sweep")
    s.add_argument("--source", required=True)
    s.add_argument("--status", required=True, choices=("DONE", "BLOCKED", "SKIPPED", "done", "blocked", "skipped"))
    s.add_argument("--reason", default="")
    s.add_argument("--cards", type=int, default=0)

    s = sub.add_parser("audit")
    s.add_argument("--json", action="store_true")

    sub.add_parser("prompt-sync")

    try:
        a = ap.parse_args(argv)
        if a.cmd == "log" and not a.file and not (a.company or a.status):
            ap.error("log needs --file or the row flags")
    except SystemExit as e:
        return 0 if e.code == 0 else 1
    p = paths(Path(a.root).resolve() if a.root else ROOT)
    handler = {"lock": cmd_lock, "claim": cmd_claim, "check-resume": cmd_check_resume, "start-apply": cmd_start_apply, "batch-approve": cmd_batch_approve,
               "log": cmd_log, "note": cmd_note, "sweep": cmd_sweep, "audit": cmd_audit, "prompt-sync": cmd_prompt_sync}[a.cmd]
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        print(handler(p, a))
        return 0
    except Gate as g:
        print(str(g))
        return 2
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
