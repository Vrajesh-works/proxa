#!/usr/bin/env python3
"""ats_watch: find fresh entry-level jobs from public feeds, with no browser and no model tokens.

Built on top of os/job_finder.py (the dashboard's Leads Refresh finder): it reuses that module's Greenhouse, Lever,
Ashby and SimplifyJobs readers, its title/location/company filters, its description screen (clearance, citizenship,
staffing, years), its defense employer list and its dedupe keys. This tool ADDS:
  - SmartRecruiters, Workable and Workday readers (boards mined from tracker.csv and applications/),
  - the vanshb03/New-Grad-2027 and speedyapply new-grad GitHub lists,
  - a wider default window (168 hours) made safe by a seen-file (outreach/ats_seen.json): each posting is listed once,
  - output to outreach/ats_candidates.csv (never tracker.csv, never review.md).

Usage (from the Proxa root):
  python3 tools/ats_watch.py run [--max-age-hours 168] [--out outreach/ats_candidates.csv] [--no-seen]
  python3 tools/ats_watch.py add <job or board url> ...     # remember boards in profile/finder_boards.txt
  python3 tools/ats_watch.py stats
It never applies, never writes tracker.csv, and a failed feed only counts as failed.
"""
import argparse
import csv
import importlib.util
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "profile" / "config.md"
TRACKER = ROOT / "tracker.csv"
MUSE_QUEUE = ROOT / "outreach" / "muse_apply_queue.csv"
LEADS_CSV = ROOT / "outreach" / "muse_leads.csv"
APPS = ROOT / "applications"
BOARDS_FILE = ROOT / "profile" / "finder_boards.txt"
SEEN_FILE = ROOT / "outreach" / "ats_seen.json"
DEFAULT_OUT = ROOT / "outreach" / "ats_candidates.csv"
COLUMNS = ["Found", "Company", "Title", "URL", "Location", "Posted", "Age", "Source", "Score", "Checked", "Why"]


def _load_finder():
    # The folder is called "os", which shadows the standard library, so load the file by path.
    spec = importlib.util.spec_from_file_location("job_finder", ROOT / "os" / "job_finder.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


jf = _load_finder()
jf.TOTAL_BUDGET_SECONDS = 300
jf.MAX_NEW_PER_REFRESH = 250
jf.SCREEN_LIMIT = 400
jf.FETCH_TIMEOUT = 25


def read_config():
    try:
        text = CONFIG.read_text(encoding="utf-8")
    except OSError:
        return {}
    return {m[1].strip().lower(): m[2].strip() for m in re.finditer(r"^- ([^:\n]+):[ \t]*(.*)$", text, re.M)}


def _post_json(url, body):
    data = json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={
        "User-Agent": jf.USER_AGENT, "Accept": "application/json", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=jf.FETCH_TIMEOUT) as response:
        return json.loads(response.read(10_000_000).decode("utf-8", errors="replace"))


# ---- extra boards found in the person's own history -------------------------------------------------------------
EXTRA_URL = [
    ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_%.-]+)", re.I)),
    ("workable", re.compile(r"apply\.workable\.com/(?:api/v\d/accounts/)?([a-z0-9_-]+)", re.I)),
]
WORKDAY_URL = re.compile(r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_%.-]+)", re.I)
NOT_EXTRA = {"api", "apply", "jobs", "embed", "v1", "v3", "widget", "en", "us"}


def extra_boards_from_text(text):
    found = set()
    for kind, rx in EXTRA_URL:
        for m in rx.finditer(text or ""):
            token = m.group(1)
            if token.lower() not in NOT_EXTRA and len(token) > 1:
                found.add(f"{kind}:{token if kind == 'smartrecruiters' else token.lower()}")
    for m in WORKDAY_URL.finditer(text or ""):
        site = m.group(3)
        if site.lower() in ("wday", "job", "en-us", "login", "userhome", "apply"):
            continue
        found.add(f"workday:{m.group(1).lower()}|{m.group(2).lower()}|{site}")  # the site name is case-sensitive
    return found


def history_texts():
    texts = jf.read_history([TRACKER, LEADS_CSV, MUSE_QUEUE])
    if APPS.is_dir():
        for path in APPS.glob("*/claim.json"):
            try:
                texts.append(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
        for path in APPS.glob("*/review.md"):
            try:
                texts.append(path.read_text(encoding="utf-8", errors="replace")[:600])
            except OSError:
                pass
    return texts


def all_boards(extra_text):
    boards = set(jf.known_boards(history_texts(), extra_text))
    for text in history_texts() + [extra_text]:
        boards |= extra_boards_from_text(text)
    for line in extra_text.splitlines():
        line = line.strip()
        if re.fullmatch(r"(greenhouse|lever|ashby|smartrecruiters|workable|workday|ghlist):\S+", line, re.I):
            boards.add(line if line.lower().startswith("workday:") or line.lower().startswith("smartrecruiters:") else line.lower())
    boards |= {"ghlist:vanshb03", "ghlist:speedyapply"}
    return sorted(boards)


# ---- readers ---------------------------------------------------------------------------------------------------
def make_readers(settings, cutoff):
    now = datetime.now(timezone.utc)

    def title_pass(title):
        return jf.title_ok(title, settings)

    def fetch_smartrecruiters(token):
        out = []
        for offset in (0, 100):
            data = jf._get_json(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&offset={offset}&country=us")
            content = data.get("content", [])
            for j in content:
                posted = jf._iso(j.get("releasedDate"))
                title = j.get("name", "")
                if not posted or posted < cutoff or not title_pass(title):
                    continue
                loc = j.get("location") or {}
                location = ", ".join(x for x in (loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()) if x)
                desc = ""
                try:
                    detail = jf._get_json(f"https://api.smartrecruiters.com/v1/companies/{token}/postings/{j.get('id')}")
                    sections = (detail.get("jobAd") or {}).get("sections") or {}
                    desc = jf._html_text(" ".join((s or {}).get("text", "") for s in sections.values()))
                except Exception:
                    pass
                out.append({"company": (j.get("company") or {}).get("name") or token, "title": title,
                            "url": f"https://jobs.smartrecruiters.com/{token}/{j.get('id')}", "location": location,
                            "remote": bool(loc.get("remote")), "posted": posted, "source": "SmartRecruiters", "desc": desc})
            if len(content) < 100:
                break
        return out

    def fetch_workable(token):
        data = jf._get_json(f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true")
        out = []
        for j in data.get("jobs", []):
            posted = jf._iso(j.get("published_on") or j.get("created_at"))
            title = j.get("title", "")
            if not posted or posted < cutoff or not title_pass(title):
                continue
            location = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
            out.append({"company": data.get("name") or token, "title": title,
                        "url": j.get("url") or j.get("shortlink") or "", "location": location,
                        "remote": bool(j.get("telecommuting")), "posted": posted, "source": "Workable",
                        "desc": jf._html_text(j.get("description") or "")})
        return out

    def fetch_workday(token):
        tenant, wd, site = token.split("|")
        host = f"https://{tenant}.{wd}.myworkdayjobs.com"
        out, seen = [], set()
        for term in ("software engineer", "new grad", "junior developer"):
            for offset in (0, 20, 40):
                data = _post_json(f"{host}/wday/cxs/{tenant}/{site}/jobs",
                                  {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
                postings = data.get("jobPostings", [])
                too_old = 0
                for j in postings:
                    text = (j.get("postedOn") or "").lower()
                    days = 0 if "today" in text else 1 if "yesterday" in text else (int(re.search(r"(\d+)", text).group(1)) if re.search(r"(\d+)", text) else 99)
                    if "30+" in text:
                        days = 99
                    if now - timedelta(days=days) < cutoff - timedelta(days=1):
                        too_old += 1
                        continue
                    path, title = j.get("externalPath", ""), j.get("title", "")
                    if not path or path in seen or not title_pass(title):
                        continue
                    seen.add(path)
                    posted, location, desc = now - timedelta(days=days), j.get("locationsText", ""), ""
                    try:
                        info = jf._get_json(f"{host}/wday/cxs/{tenant}/{site}{path}").get("jobPostingInfo", {})
                        posted = jf._iso(info.get("startDate")) or posted
                        location = info.get("location") or location
                        desc = jf._html_text(info.get("jobDescription") or "")
                    except Exception:
                        pass
                    out.append({"company": tenant.replace("-", " ").title(), "title": title,
                                "url": f"{host}/{site}{path}", "location": location, "remote": False,
                                "posted": posted, "source": "Workday", "desc": desc})
                if len(postings) < 20 or too_old >= 15:
                    break
        return out

    def _resolve(url):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": jf.USER_AGENT})
            with urllib.request.urlopen(request, timeout=12) as response:
                return response.geturl()
        except Exception:
            return url

    def fetch_ghlist(token):
        out = []
        if token == "vanshb03":
            text = urllib.request.urlopen(urllib.request.Request(
                "https://raw.githubusercontent.com/vanshb03/New-Grad-2027/main/README.md", headers={"User-Agent": jf.USER_AGENT}),
                timeout=30).read().decode("utf-8", errors="replace")
            year = now.year
            for line in text.splitlines():
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) < 5 or not cells[0].startswith("**"):
                    continue
                m = re.search(r"([A-Z][a-z]{2}) (\d{1,2})", cells[4])
                href = re.search(r'href="([^"]+)"', cells[3])
                if not m or not href:
                    continue
                try:
                    posted = datetime.strptime(f"{m.group(1)} {m.group(2)} {year}", "%b %d %Y").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if posted > now + timedelta(days=2):
                    posted = posted.replace(year=year - 1)
                title = re.sub(r"<[^>]+>|\*", "", cells[1]).strip()
                company = re.sub(r"<[^>]+>|\*", "", cells[0]).strip()
                if posted < cutoff or not title_pass(title):
                    continue
                out.append({"company": company, "title": title, "url": _resolve(href.group(1)), "location": cells[2],
                            "remote": "remote" in cells[2].lower(), "posted": posted, "source": "GitHub vanshb03"})
        elif token == "speedyapply":
            text = urllib.request.urlopen(urllib.request.Request(
                "https://raw.githubusercontent.com/speedyapply/2026-SWE-College-Jobs/main/NEW_GRAD_USA.md",
                headers={"User-Agent": jf.USER_AGENT}), timeout=30).read().decode("utf-8", errors="replace")
            for line in text.splitlines():
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) < 6 or not re.search(r"\d+\s*[dhw]", cells[5]):
                    continue
                href = re.search(r'href="([^"]+)"', cells[4])
                age = re.search(r"(\d+)\s*([dhw])", cells[5])
                if not href or not age:
                    continue
                n, unit = int(age.group(1)), age.group(2)
                posted = now - (timedelta(hours=n) if unit == "h" else timedelta(days=n) if unit == "d" else timedelta(weeks=n))
                company = re.sub(r"<[^>]+>|\*", "", cells[0]).strip()
                title = re.sub(r"<[^>]+>|\*", "", cells[1]).strip()
                if posted < cutoff or not title_pass(title):
                    continue
                out.append({"company": company, "title": title, "url": href.group(1), "location": cells[2],
                            "remote": "remote" in cells[2].lower(), "posted": posted, "source": "GitHub speedyapply"})
        return out

    return {"smartrecruiters": fetch_smartrecruiters, "workable": fetch_workable, "workday": fetch_workday,
            "ghlist": fetch_ghlist}


# ---- run -------------------------------------------------------------------------------------------------------
def review_known():
    urls, pairs = set(), set()
    if APPS.is_dir():
        for path in APPS.glob("*/review.md"):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            u = re.search(r"^URL:\s*(.+)$", text, re.M)
            c = re.search(r"^Company:\s*(.+)$", text, re.M)
            t = re.search(r"^Title:\s*(.+)$", text, re.M)
            if u:
                urls.add(jf._url_key(u.group(1)))
            if c and t:
                pairs |= jf.pair_keys(c.group(1), t.group(1))
    return urls, pairs


# Extra filters on top of the dashboard finder's (config "Finder ..." lines): applied only by this tool.
EXTRA_EXCLUDE = ["fpga", "asic", "design verification", "compliance", "business development", "specialist", "sales",
                 "marketing", "customer success", "account", "security analyst", "devops engineer", "site reliability"]
EXTRA_SKIP_COMPANIES = ["bytedance", "tiktok", "shield ai", "shield", "beaconfire", "synergisticit", "genesis10"]


def cmd_run(args):
    config = read_config()
    settings = jf.settings_from_config(config)
    base = [w for w in (config.get("finder exclude titles") or jf.DEFAULT_EXCLUDE).split(",") if w.strip()]
    settings["exclude_re"] = jf._phrase_regex([w.strip().lower() for w in base] + EXTRA_EXCLUDE)
    settings["skip_companies"] = list(settings["skip_companies"]) + EXTRA_SKIP_COMPANIES
    settings["max_age_hours"] = args.max_age_hours
    settings["sources"] = {"greenhouse", "lever", "ashby", "simplify", "smartrecruiters", "workable", "workday", "ghlist"}
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=args.max_age_hours)
    extra = BOARDS_FILE.read_text(encoding="utf-8") if BOARDS_FILE.is_file() else ""
    boards = all_boards(extra)
    fetchers = {**jf.FETCHERS, **make_readers(settings, cutoff)}
    urls, pairs = set(), set()
    for path, uc, cc, tc in ((TRACKER, "URL", "Company", "Title"), (LEADS_CSV, "URL", "Company", "Role"),
                             (MUSE_QUEUE, "URL", "Company", "Role")):
        u, p = jf.known_from_csv(path, uc, cc, tc)
        urls |= u
        pairs |= p
    u, p = review_known()
    urls |= u
    pairs |= p
    seen = {}
    if not args.no_seen and SEEN_FILE.is_file():
        try:
            seen = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        except ValueError:
            seen = {}
    urls |= set(seen)
    jobs, report = jf.find_jobs(settings, boards, urls, pairs, now=now, fetchers=fetchers,
                                simplify=jf.fetch_simplify)
    tech = re.compile(r"(software|engineer|developer|programmer|\bswe\b|full.?stack|back.?end|front.?end|web|platform|"
                      r"application|mobile|cloud|infrastructure|systems)", re.I)
    nontech = re.compile(r"\b(rn|nurse|nursing|clinical|physician|therapist|pharmac\w*|mechanical|electrical|civil|chemical|"
                         r"manufacturing|process engineer|field|technician|design engineer|r&d/product dvl)\b", re.I)
    jobs = [j for j in jobs if tech.search(j["title"]) and not nontech.search(j["title"])]
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    rows = []
    for j in jobs:
        hours = max(0, int((now - j["posted"]).total_seconds() // 3600))
        age = "under 1 hour" if hours < 1 else (f"{hours} hours" if hours < 48 else f"{hours // 24} days")
        rows.append({"Found": stamp, "Company": j["company"], "Title": j["title"], "URL": j["url"],
                     "Location": j["location"], "Posted": j["posted"].astimezone().strftime("%Y-%m-%d %H:%M"),
                     "Age": age, "Source": j["source"], "Score": int(jf.score(j, now)),
                     "Checked": "yes" if j.get("checked") else "no",
                     "Why": "entry-level title, US, description screened (no clearance, citizenship, staffing, 4+ years)"})
        seen[jf._url_key(j["url"])] = stamp
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.is_file() and out.stat().st_size > 200 and not args.no_seen:
        # keep the previous run's list: a posting is listed only once, so overwriting would lose unread candidates
        out.replace(out.with_name(out.stem + "_" + datetime.fromtimestamp(out.stat().st_mtime).strftime("%Y%m%d_%H%M") + out.suffix))
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    if not args.no_seen:
        SEEN_FILE.write_text(json.dumps(seen, indent=0), encoding="utf-8")
    print(f"boards read {report['boards']} failed {report['failed']} postings seen {report['seen_jobs']} "
          f"already known {report.get('already_known', 0)} new candidates {len(rows)} -> {out}")
    if report.get("failed_boards"):
        print("failed: " + ", ".join(report["failed_boards"][:12]) + (" ..." if len(report["failed_boards"]) > 12 else ""))
    if report.get("screened_out"):
        print("screened out: " + ", ".join(f"{k} {v}" for k, v in report["screened_out"].items()))
    for r in rows[:15]:
        print(f"  {r['Age']:>10}  {r['Company'][:24]:24} {r['Title'][:60]}  [{r['Source']}]")
    return 0


def cmd_add(args):
    existing = BOARDS_FILE.read_text(encoding="utf-8") if BOARDS_FILE.is_file() else ""
    new = set()
    for url in args.urls:
        new |= jf.boards_from_text(url) | extra_boards_from_text(url)
    lines = set(existing.split())
    added = sorted(b for b in new if b not in lines)
    if added:
        with open(BOARDS_FILE, "a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write("\n".join(added) + "\n")
    print(f"added {len(added)} board(s): {', '.join(added) or 'none (already known or not recognised)'}")
    return 0


def cmd_stats(args):
    extra = BOARDS_FILE.read_text(encoding="utf-8") if BOARDS_FILE.is_file() else ""
    boards = all_boards(extra)
    kinds = {}
    for b in boards:
        kinds[b.split(":")[0]] = kinds.get(b.split(":")[0], 0) + 1
    seen = json.loads(SEEN_FILE.read_text()) if SEEN_FILE.is_file() else {}
    print(f"{len(boards)} boards: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) + f"; seen file {len(seen)} postings")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--max-age-hours", type=float, default=168)
    run.add_argument("--out", default=str(DEFAULT_OUT))
    run.add_argument("--no-seen", action="store_true", help="ignore and do not update outreach/ats_seen.json")
    add = sub.add_parser("add")
    add.add_argument("urls", nargs="+")
    sub.add_parser("stats")
    args = parser.parse_args()
    return {"run": cmd_run, "add": cmd_add, "stats": cmd_stats}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
