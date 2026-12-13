"""Job finder for the Leads page Refresh button.

Reads public job feeds (Greenhouse, Lever and Ashby employer boards, plus the public SimplifyJobs new-grad
listing), keeps the jobs posted recently that fit the person who uses the system, and returns them as lead rows.
Everything that depends on the person comes from profile/config.md ("Finder ..." lines) and the person's own
history (tracker.csv, applications/, the leads already saved), so the same code serves a data analyst, a nurse
or a software engineer: only the config lines change.

Rules this module keeps (see AGENTS.md):
- only an employer timestamp (Greenhouse first_published, Lever createdAt, Ashby publishedAt) or the Simplify
  listing's date_posted counts as "posted"; a job without a date is never shown as new;
- never invents a field: a missing location or experience level stays empty;
- no network failure stops a refresh: a failed feed is counted and skipped.
"""
import csv
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

USER_AGENT = "Mozilla/5.0 ProxaOS-Finder"
FETCH_TIMEOUT = 15
TOTAL_BUDGET_SECONDS = 80
MAX_NEW_PER_REFRESH = 60
SCREEN_LIMIT = 120  # candidates whose description is read before the list is cut to MAX_NEW_PER_REFRESH
SIMPLIFY_URL = "https://raw.githubusercontent.com/SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json"

# Defaults for a software engineer. Every one can be replaced by a "Finder ..." line in profile/config.md.
DEFAULT_ROLES = ("software engineer, software developer, full stack, fullstack, backend, back end, frontend, front end, "
                 "web developer, application developer, platform engineer, new grad, university graduate, early career, "
                 "associate engineer, junior engineer")
DEFAULT_EXCLUDE = ("senior, sr., staff, principal, lead, manager, director, head of, architect, vice president, vp, "
                   "intern, internship, co-op, apprentice, machine learning, ml engineer, data engineer, data scientist, "
                   "data analyst, research scientist, quality, qa, sdet, test engineer, test automation, solutions engineer, "
                   "sales engineer, support engineer, field engineer, firmware, embedded, hardware, mechanical, electrical, "
                   "civil, nurse, technician, recruiter")
DEFAULT_SKIP_COMPANIES = "Epic, Palantir"
DEFAULT_MAX_AGE_HOURS = 36
# Employer boards to read when nothing better is known. A wrong token only costs one failed request. The person's
# own history (companies already seen in tracker.csv and leads) and profile/finder_boards.txt add to this list.
SEED_BOARDS = [
    "greenhouse:airbnb", "greenhouse:stripe", "greenhouse:databricks", "greenhouse:datadog", "greenhouse:cloudflare",
    "greenhouse:coinbase", "greenhouse:discord", "greenhouse:dropbox", "greenhouse:figma", "greenhouse:gitlab",
    "greenhouse:instacart", "greenhouse:lyft", "greenhouse:pinterest", "greenhouse:reddit", "greenhouse:robinhood",
    "greenhouse:twilio", "greenhouse:verkada", "greenhouse:rubrik", "greenhouse:asana", "greenhouse:brex",
    "greenhouse:carta", "greenhouse:chime", "greenhouse:duolingo", "greenhouse:elastic", "greenhouse:mongodb",
    "greenhouse:okta", "greenhouse:squarespace", "greenhouse:samsara", "greenhouse:gusto", "greenhouse:affirm",
    "greenhouse:benchling", "greenhouse:retool", "greenhouse:vercel", "greenhouse:anthropic", "greenhouse:scaleai",
    "greenhouse:liftoff", "greenhouse:whatnot", "greenhouse:flexport", "greenhouse:webflow", "greenhouse:fivetran",
    "lever:palantir", "lever:spotify", "lever:plaid", "lever:attentive", "lever:wealthfront", "lever:kraken123",
    "ashby:ramp", "ashby:notion", "ashby:openai", "ashby:linear", "ashby:sierra", "ashby:benchling", "ashby:evenup",
    "ashby:secureframe", "ashby:spruceid", "ashby:parallel", "ashby:cohere", "ashby:snowflake", "ashby:supabase",
]
NON_US = re.compile(
    r"\b(canada|toronto|vancouver|montreal|india|bangalore|bengaluru|hyderabad|pune|mumbai|gurgaon|united kingdom|\buk\b|london|"
    r"ireland|dublin|germany|berlin|munich|france|paris|spain|madrid|barcelona|netherlands|amsterdam|poland|warsaw|krakow|"
    r"israel|tel aviv|singapore|australia|sydney|melbourne|japan|tokyo|china|beijing|shanghai|brazil|sao paulo|mexico|"
    r"argentina|colombia|emea|apac|latam|europe|asia|philippines|vietnam|ukraine|romania|portugal|sweden|stockholm|"
    r"switzerland|zurich|czech|prague|hungary|budapest|turkey|egypt|nigeria|kenya|south africa|dubai|uae)\b", re.I)
ENTRY = re.compile(r"(new grad|new graduate|university grad|early career|junior|\bjr\b|associate|entry|\bengineer i\b|"
                   r"\bdeveloper i\b|engineer 1\b|developer 1\b|graduate|campus)", re.I)


def _words(value):
    return [w.strip().lower() for w in re.split(r"[,;/\n]", value or "") if w.strip()]


def _phrase_regex(phrases):
    parts = []
    for p in phrases:
        escaped = re.escape(p)
        parts.append(r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])" if p[-1:].isalnum() else r"(?<![a-z0-9])" + escaped)
    return re.compile("|".join(parts), re.I) if parts else None


def settings_from_config(config):
    """The person's filters. `config` is the lowercased 'key: value' map of profile/config.md."""
    roles = _words(config.get("finder roles") or DEFAULT_ROLES)
    exclude = _words(config.get("finder exclude titles") or DEFAULT_EXCLUDE)
    # The person's own never-apply roles join the exclusions (role names, not the dated note in brackets).
    never = re.sub(r"\(.*?\)", "", config.get("never apply to", ""))
    exclude += [w for w in _words(never) if 3 <= len(w) <= 40]
    skip = _words(config.get("finder skip companies") or DEFAULT_SKIP_COMPANIES)
    try:
        hours = float(re.search(r"\d+(\.\d+)?", config.get("finder max age hours", "") or "").group())
    except (AttributeError, ValueError):
        hours = DEFAULT_MAX_AGE_HOURS
    return {
        "role_re": _phrase_regex(roles), "exclude_re": _phrase_regex(exclude), "roles": roles,
        "skip_companies": skip, "max_age_hours": hours,
        "sources": set(_words(config.get("finder sources") or "greenhouse, lever, ashby, simplify")),
        "us_only": config.get("finder location") is None or "united states" in config["finder location"].lower(),  # blank = any country
    }


def title_ok(title, settings):
    t = (title or "").strip()
    if not t or not settings["role_re"] or not settings["role_re"].search(t):
        return False
    return not (settings["exclude_re"] and settings["exclude_re"].search(t))


def location_ok(location, remote, settings):
    if not settings["us_only"]:
        return True
    loc = (location or "").strip()
    if not loc:
        return bool(remote)
    # "New Mexico" is a US state, not Mexico.
    return not NON_US.search(re.sub(r"\bnew mexico\b", "", loc, flags=re.I))


def company_ok(company, settings):
    c = re.sub(r"[^a-z0-9 ]+", " ", (company or "").lower()).split()
    return not any(s.split() and c[:len(s.split())] == s.split() for s in settings["skip_companies"])


def _get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
        return json.loads(response.read(25_000_000).decode("utf-8", errors="replace"))


def _iso(ts):
    """A datetime (UTC) from an ISO string, epoch seconds or epoch milliseconds, or None."""
    if ts in (None, ""):
        return None
    try:
        if isinstance(ts, (int, float)) or re.fullmatch(r"\d{9,13}", str(ts)):
            n = float(ts)
            return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, tz=timezone.utc)
        parsed = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


# ---- Screening of the job description (a title alone cannot tell clearance, citizenship, agencies or years) ----
CLEARANCE_RE = re.compile(
    r"(security clearance|clearance (?:is |will be )?(?:required|needed)|active (?:secret|top secret|ts)\b|\bts/sci\b|top secret|"
    r"\bsecret clearance\b|public trust|polygraph|\bdod\b.{0,30}clearance|ability to obtain (?:a |an )?(?:u\.?s\.? )?(?:government |security )?clearance|"
    r"eligib\w+ (?:to obtain|for) (?:a |an )?(?:security )?clearance|\bsci eligib)", re.I)
CITIZEN_RE = re.compile(
    r"(u\.?s\.? citizen(?:ship|s)?(?: (?:is |are )?(?:required|only|needed))?|citizenship (?:is |will be )?(?:required|needed)|"
    r"must be (?:a )?(?:u\.?s\.? )?citizen|\bu\.?s\.? persons?\b|\bitar\b|export[- ]control|\bear99\b|"
    r"(?:green card|permanent resident)s? (?:holder )?(?:or|and) (?:u\.?s\.? )?citizens?|citizens? or (?:lawful )?permanent residents?)", re.I)
EEO_CONTEXT = re.compile(r"(discriminat|regardless of|protected (?:class|status)|equal opportunity|national origin|veteran|disabilit|inclusive|"
                         r"without regard|reasonable accommodation)", re.I)
STAFFING_RE = re.compile(r"(\bour client\b|on behalf of (?:our|a) client|\bstaffing\b|recruiting (?:firm|agency)|recruitment (?:firm|agency)|"
                         r"third[- ]party recruit|\bc2c\b|corp[- ]to[- ]corp|\bw2 contract|contract[- ]to[- ]hire|\bour direct client\b)", re.I)
YEARS_RE = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|to|or more)?\s*(\d{1,2})?\s*\+?\s*years?(?:['’]s)?(?:\s+of)?(?:\s+(?:relevant|related|professional|hands[- ]on|industry|work|full[- ]time|software|engineering|development))*\s+(?:experience|exp\b)", re.I)
MAX_YEARS_ALLOWED = 3  # config says skip 4+ years


def _flagged(rx, text, window=160):
    """True when `rx` matches somewhere that is not inside an equal-opportunity sentence (same sentence only)."""
    split = re.compile(r"(?<=[a-z0-9\)])[.!?]\s+(?=[A-Z])")
    for m in rx.finditer(text):
        before = split.split(text[max(0, m.start() - window): m.start()])[-1]
        after = split.split(text[max(0, m.end() - 1): m.end() + window])[0]
        if not EEO_CONTEXT.search(before + " " + after):
            return True
    return False

def screen_text(text, title="", company="", max_years=MAX_YEARS_ALLOWED):
    """Reasons to drop a job, from its description. Empty list means nothing disqualifying was found.
    `max_years` is the most years of experience the person can show (config "Finder max years")."""
    text = re.sub(r"\s+", " ", text or "")
    reasons = []
    if _flagged(CLEARANCE_RE, text):
        reasons.append("clearance")
    if _flagged(CITIZEN_RE, text):
        reasons.append("citizenship or US person")
    if STAFFING_RE.search(text[:4000]):
        reasons.append("staffing or agency posting")
    need = 0
    for m in YEARS_RE.finditer(text):
        low = int(m.group(1))
        if m.group(2) and not re.search(r"(?:or more|\+|plus)", m.group(0), re.I):
            low = min(low, int(m.group(2)))  # a range "2-4 years" needs the low end
        need = max(need, low) if low <= 15 else need
    if need > max_years:
        reasons.append(f"needs {need}+ years")
    return reasons


def _html_text(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html or "")
    html = re.sub(r"(?i)<br\s*/?>|</(p|li|div|h\d|ul|ol)>", "\n", html)
    text = re.sub(r"<[^>]+>", " ", html)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&#39;", "'"), ("&quot;", '"'), ("&rsquo;", "'")):
        text = text.replace(a, b)
    return re.sub(r"[ \t]+", " ", text)


# Employers whose jobs need a security clearance, US citizenship or a US-person export-control status. A person on a
# student visa (F-1 OPT) cannot take them, so the finder never lists them and the Leads page hides any already saved.
# Edit this list when a new defense, government or ITAR employer keeps showing up.
DEFENSE_EMPLOYERS = (
    "l3harris, lockheed, lockheed martin, northrop, northrop grumman, raytheon, rtx, collins aerospace, pratt & whitney, "
    "pratt and whitney, general dynamics, gdit, bae systems, booz allen, saic, leidos, caci, anduril, spacex, "
    "blue origin, sierra nevada, sierra space, huntington ingalls, textron, boeing, parsons, peraton, mitre, mantech, "
    "two six, palantir, shield ai, palladyne, sparksoft, draper, mit lincoln laboratory, lincoln laboratory, sandia, "
    "los alamos, lawrence livermore, oak ridge, riverside research, intuitive research, sigma defense, "
    "space dynamics laboratory, naval nuclear laboratory, honeywell aerospace, honeywell federal, aerospace corporation, "
    "the aerospace corporation, jacobs, amentum, kbr, vectrus, aerojet, l3, curtiss-wright, bwx technologies, "
    "rocket lab, firefly aerospace, relativity space, varda, saronic, epirus, hadrian, true anomaly, apex space, "
    "impulse space, stoke space, ursa major, vannevar, applied intuition federal, str, grvty, m9 solutions, smx, "
    "bespoke technologies, dlh, dcs corp, kratos, mercury systems, cubic, maxar, vantor, planet federal, nga, "
    "federal reserve, department of defense, us air force, us navy, us army, nasa jpl, jet propulsion laboratory, "
    "johns hopkins applied physics, applied physics laboratory, mit lincoln, charles stark draper, noblis, "
    "sri international federal, cna, ida, institute for defense analyses, mitretek, aeroviroment, aerovironment, "
    "general atomics, eagle eye, ultra electronics, cobham, frequentis, viasat government, viasat"
)
_DEFENSE_WORDS = sorted({w.strip() for w in DEFENSE_EMPLOYERS.split(",") if w.strip()}, key=len, reverse=True)
DEFENSE_RE = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(w) for w in _DEFENSE_WORDS) + r")(?![a-z0-9])", re.I)


def is_defense_company(name):
    """True for a company the finder never lists (clearance, citizenship or US-person employers)."""
    return bool(name and DEFENSE_RE.search(name))


def _page_description(url):
    """Best effort: the description from the job page (JSON-LD JobPosting, else the visible text). '' when it cannot be read."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
        with urllib.request.urlopen(request, timeout=8) as response:
            html = response.read(1_500_000).decode("utf-8", errors="replace")
    except Exception:
        return ""
    for block in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in (data if isinstance(data, list) else [data]):
            if isinstance(item, dict) and str(item.get("@type", "")).lower() == "jobposting" and item.get("description"):
                return _html_text(str(item["description"]))
    text = _html_text(html)
    return text if len(text) > 800 else ""

def fetch_description(job):
    """The job's description text, or '' when it cannot be read. Lever and Ashby carry it in the feed; Greenhouse needs one request."""
    if (job.get("desc") or "").strip():
        return job["desc"].strip()
    gh = job.get("gh")
    if not gh and job.get("url", "").startswith("http"):
        return _page_description(job["url"])
    if gh:
        try:
            data = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{gh[0]}/jobs/{gh[1]}")
            return _html_text(data.get("content") or "")
        except Exception:
            return ""
    return ""


def fetch_greenhouse(token):
    data = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs")
    out = []
    for j in data.get("jobs", []):
        out.append({"company": j.get("company_name") or token.replace("-", " ").title(), "title": j.get("title", ""),
                    "url": j.get("absolute_url", ""), "location": (j.get("location") or {}).get("name", ""),
                    "remote": False, "posted": _iso(j.get("first_published")), "source": "Greenhouse",
                    "gh": (token, j.get("id")) if j.get("id") else None})
    return out


def fetch_lever(token):
    data = _get_json(f"https://api.lever.co/v0/postings/{token}?mode=json")
    out = []
    for j in data if isinstance(data, list) else []:
        cats = j.get("categories") or {}
        out.append({"company": token.replace("-", " ").title(), "title": j.get("text", ""), "url": j.get("hostedUrl", ""),
                    "location": cats.get("location", "") or "", "remote": (j.get("workplaceType") or "") == "remote",
                    "posted": _iso(j.get("createdAt")), "source": "Lever",
                    "desc": " ".join([j.get("descriptionPlain") or "", " ".join((x.get("text", "") + " " + _html_text(x.get("content", ""))) for x in (j.get("lists") or [])), j.get("additionalPlain") or ""])})
    return out


def fetch_ashby(token):
    data = _get_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}")
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        out.append({"company": token.replace("-", " ").title(), "title": j.get("title", ""), "url": j.get("jobUrl", ""),
                    "location": j.get("location", "") or "", "remote": bool(j.get("isRemote")),
                    "posted": _iso(j.get("publishedAt")), "source": "Ashby",
                    "desc": j.get("descriptionPlain") or _html_text(j.get("descriptionHtml") or "")})
    return out


def fetch_simplify():
    out = []
    for j in _get_json(SIMPLIFY_URL):
        if not j.get("active", True) or j.get("is_visible") is False:
            continue
        if "citizenship" in (j.get("sponsorship") or "").lower():
            continue  # "U.S. Citizenship is Required"
        locations = j.get("locations") or []
        out.append({"company": j.get("company_name", ""), "title": j.get("title", ""), "url": j.get("url", ""),
                    "location": "; ".join(locations[:3]), "remote": any("remote" in str(x).lower() for x in locations),
                    "posted": _iso(j.get("date_posted")), "source": "Simplify list"})
    return out


FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}
BOARD_URL = [
    ("greenhouse", re.compile(r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_app\?for=)?([a-z0-9_-]+)", re.I)),
    ("greenhouse", re.compile(r"my\.greenhouse\.io/jobs/([a-z0-9_-]+)", re.I)),
    ("greenhouse", re.compile(r"greenhouse\.io/embed/job_app\?for=([a-z0-9_-]+)", re.I)),
    ("lever", re.compile(r"jobs\.lever\.co/([a-z0-9_-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([a-z0-9_.%-]+)", re.I)),
]
NOT_TOKENS = {"embed", "jobs", "job_app", "api", "v1", "boards", "apply"}


def boards_from_text(text):
    found = set()
    for kind, rx in BOARD_URL:
        for m in rx.finditer(text or ""):
            token = m.group(1).lower()
            if token not in NOT_TOKENS and len(token) > 1:
                found.add(f"{kind}:{token}")
    return found


def known_boards(read_text_files, extra_file_text=""):
    """Boards to read: the seed list, boards named in the person's own history, and profile/finder_boards.txt."""
    boards = set(SEED_BOARDS)
    for text in read_text_files:
        boards |= boards_from_text(text)
    for line in (extra_file_text or "").splitlines():
        line = line.strip().lower()
        if re.fullmatch(r"(greenhouse|lever|ashby):[a-z0-9_.-]+", line):
            boards.add(line)
    return sorted(boards)


def _norm(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def pair_keys(company, title):
    """Company+title keys: the full title, and the title without brackets, a trailing location or requisition code."""
    c = _norm(company)
    t = title or ""
    keys = {(c, _norm(t))}
    short = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    short = re.split(r"\s[-\u2013\u2014|,]\s", short)[0]
    short = re.sub(r"\b(req|job|id|r)[ #-]*\d+\b|#\d+", " ", short, flags=re.I)
    if _norm(short):
        keys.add((c, _norm(short)))
    return keys


def _url_key(url):
    return (url or "").strip().lower().split("#")[0].split("?")[0].rstrip("/")


def score(job, now):
    s = 0
    if ENTRY.search(job["title"]):
        s += 50
    age_h = (now - job["posted"]).total_seconds() / 3600
    s += max(0, 30 - age_h)  # fresher first
    if "united states" in job["location"].lower() or ", " in job["location"]:
        s += 3
    return s


def find_jobs(settings, boards, seen_urls, seen_pairs, now=None, fetchers=None, simplify=None, since=None):
    """Returns (jobs, report). `seen_urls` are _url_key values and `seen_pairs` are (company, title) _norm pairs
    already known (leads, tracker, applications). `since` widens the window after a long break (a datetime)."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=settings["max_age_hours"])
    if since and since < cutoff:
        cutoff = max(since, now - timedelta(days=7))
    fetchers = fetchers or FETCHERS
    raw, report = [], {"boards": 0, "failed": 0, "seen_jobs": 0, "fresh": 0}
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    wanted = [b for b in boards if b.split(":")[0] in settings["sources"]]
    report["failed_boards"] = []
    pool = ThreadPoolExecutor(max_workers=16)
    try:
        futures = {pool.submit(fetchers[b.split(":")[0]], b.split(":", 1)[1]): b for b in wanted if b.split(":")[0] in fetchers}
        if "simplify" in settings["sources"]:
            futures[pool.submit(simplify or fetch_simplify)] = "simplify:list"
        try:
            for future in as_completed(futures, timeout=max(5, deadline - time.monotonic())):
                try:
                    raw.extend(future.result())
                    report["boards"] += 1
                except Exception as e:
                    report["failed"] += 1
                    report["failed_boards"].append(f"{futures[future]} ({type(e).__name__})")
        except Exception:  # time budget used up: keep what arrived
            late = [futures[f] for f in futures if not f.done()]
            report["failed"] += len(late)
            report["failed_boards"].extend(f"{b} (timed out)" for b in late)
    finally:
        # Do not wait for feeds that are still running: that would make the time budget meaningless.
        pool.shutdown(wait=False, cancel_futures=True)
    seen_now, jobs = set(), []
    for j in raw:
        report["seen_jobs"] += 1
        posted = j.get("posted")
        if not posted or posted < cutoff or posted > now + timedelta(hours=2):
            continue  # no employer date, too old, or a date in the future
        if not (j["url"].startswith("http") and title_ok(j["title"], settings) and location_ok(j["location"], j["remote"], settings)
                and company_ok(j["company"], settings)):
            continue
        key, pairs = _url_key(j["url"]), pair_keys(j["company"], j["title"])
        if key in seen_urls or key in seen_now or (pairs & seen_pairs) or (pairs & seen_now):
            report["already_known"] = report.get("already_known", 0) + 1
            continue
        seen_now.add(key)
        seen_now.update(pairs)
        jobs.append(j)
    jobs.sort(key=lambda j: score(j, now), reverse=True)
    jobs = jobs[:SCREEN_LIMIT]
    # Read each candidate's description and drop clearance, citizenship, agency and 4+ year jobs.
    report["screened_out"] = {}
    texts = {}
    if jobs:
        with ThreadPoolExecutor(max_workers=12) as pool:
            for job, text in zip(jobs, pool.map(lambda x: fetch_description(x), jobs)):
                texts[id(job)] = text
    kept = []
    for j in jobs:
        text = texts.get(id(j), "")
        if DEFENSE_RE.search(j["company"]):
            report["screened_out"]["defense or clearance employer"] = report["screened_out"].get("defense or clearance employer", 0) + 1
            continue
        if text:
            reasons = screen_text(text, j["title"], j["company"])
            if reasons:
                for r in reasons:
                    report["screened_out"][r] = report["screened_out"].get(r, 0) + 1
                continue
            j["checked"] = True
        else:
            report["unverified"] = report.get("unverified", 0) + 1
            continue  # the description could not be read, so it is not shown: you never have to check it yourself
        kept.append(j)
    report["fresh"] = len(kept)
    return kept[:MAX_NEW_PER_REFRESH], report


def to_lead_rows(jobs, settings, stamp, columns, now=None):
    """Lead rows (lists in `columns` order) for append_leads. Type FINDER."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for j in jobs:
        hours = max(0, int((now - j["posted"]).total_seconds() // 3600))
        age = "under an hour ago" if hours < 1 else (f"{hours} hours ago" if hours < 48 else f"{hours // 24} days ago")
        values = {
            "Saved": stamp, "Type": "FINDER", "Company": j["company"], "Role": j["title"], "Location": j["location"],
            "URL": j["url"], "Posted": j["posted"].astimezone().strftime("%Y-%m-%d %H:%M"),
            "Experience level": "Entry level" if ENTRY.search(j["title"]) else "",
            "Description": f"{j['title']} at {j['company']}. {j['location']}. Found on {j['source']}.".replace("  ", " "),
            "Why relevant": (f"Job finder: posted {age} (employer date from {j['source']}), title fits your roles. "
                             + ("Description checked: no clearance, citizenship or US-person wording, not an agency, under 4 years needed; not in your tracker."
                                if j.get("checked") else "Description NOT checked (no text in the feed): verify clearance and experience before applying; not in your tracker.")),
            "Notes": "Finder",
        }
        rows.append([values.get(c, "") for c in columns])
    return rows


def read_history(paths):
    """Texts of the files that name companies the person already handled (for board discovery)."""
    texts = []
    for p in paths:
        try:
            texts.append(open(p, encoding="utf-8-sig", errors="replace").read())
        except OSError:
            pass
    return texts


def known_from_csv(path, url_col, company_col, title_col):
    urls, pairs = set(), set()
    try:
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            for row in csv.DictReader(f):
                if row.get(url_col):
                    urls.add(_url_key(row[url_col]))
                if row.get(company_col) and row.get(title_col):
                    pairs |= pair_keys(row[company_col], row[title_col])
    except OSError:
        pass
    return urls, pairs
