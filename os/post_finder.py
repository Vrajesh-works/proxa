"""Post finder for the Posts page Refresh button.

Reads jobboardpage.com, a public board of LinkedIn hiring posts (no sign-in, and LinkedIn itself is never opened),
keeps the posts that fit the person who uses the system, and returns them as lead rows (type POST).
Everything that depends on the person comes from profile/config.md, the same "Finder ..." lines the job finder uses
(roles, excluded titles, location, skipped companies, max years) plus optional "Post ..." lines (see post_settings).

Rules this module keeps (see AGENTS.md):
- the board's role, level and company tags are auto-generated and often wrong, so every decision is made from the
  post text itself, never from a tag alone; a post that is unclear is skipped, never guessed;
- agency recruiters, headhunters and staffing, consulting or contract posts are skipped; a poster whose company the headline does not name is kept with the company left empty (the row says to check it);
- never invents a field: a missing email or apply link stays empty;
- no network failure stops a refresh: a failed page is counted and skipped.
"""
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import job_finder as jf

BOARD_URL = "https://jobboardpage.com/"
USER_AGENT = jf.USER_AGENT
FETCH_TIMEOUT = 25
TOTAL_BUDGET_SECONDS = 80
MAX_NEW_PER_REFRESH = 60
DEFAULT_CATEGORIES = "Engineering, Frontend, Backend, DevOps"
DEFAULT_MAX_PAGES = 5  # the board shows 24 posts a page
DEFAULT_MAX_AGE_HOURS = 72  # the board refreshes about once a day, so a post is rarely younger than a day
# The board's role filter values, keyed by lowercase name.
BOARD_CATEGORIES = {c.lower(): c for c in (
    "Engineering", "Frontend", "Backend", "AI/ML", "Data", "QA", "DevOps", "Security", "Design", "Product", "Marketing",
    "Sales", "Support", "Finance", "Legal", "Recruiting", "Healthcare", "Operations", "Executive", "Other")}

# The poster's headline or company is an agency, not the hiring company.
AGENCY_RE = re.compile(
    r"(staffing|recruit(?:ing|ment|er)s?\s+(?:firm|agency|services|solutions|group|partners)|\bhead[- ]?hunter|talent (?:solutions|partners|acquisition (?:firm|agency))|"
    r"\bconsult(?:ing|ancy|ants)\b|it services|\bit solutions|outsourc|\bmanpower|\bworkforce\b|\bplacement|\bon behalf of\b|"
    r"\bour (?:direct )?client\b|\bc2c\b|corp[- ]to[- ]corp|\bw2\b|\bvendor\b|\bbench sales\b|\bfreelance recruiter)", re.I)
RECRUITING_NAME_RE = re.compile(r"(\brecruiting\b|\brecruitment\b|\bstaffing\b|\btalent\b|\bhr\s+solutions\b)", re.I)
# Contract, vendor and visa wording that marks an agency or contract posting (a company hiring its own staff does not write this).
CONTRACT_RE = re.compile(
    r"(\bc2c\b|corp[- ]to[- ]corp|\bw2\b|\b1099\b|implementation partner|prime vendor|end client|direct client|bill rate|\bgc[- ]?ead\b|"
    r"\bh1b\b.{0,20}transfer|\bopt\b.{0,12}\bcpt\b|\busc\b|duration\W{0,3}\d+\+?\s*(?:months?|mos?|years?)|\d+\+?\s*months? (?:contract|duration|project)|"
    r"contract (?:position|role|basis|to hire)|local candidates|\bvendor\b)", re.I)
# A line of skills or requirements is not a job title.
NOT_TITLE_RE = re.compile(r"(skills?\b|experience|knowledge|\byears?\b|ability|proficien|\bmust\b|required|responsib|expertise|\bwith\b)", re.I)
HIRING_PREFIX_RE = re.compile(r"^(?:we'?re|we are|now|urgent(?:ly)?|immediate)?\s*hiring\W*", re.I)
# Years of experience: "4+ years of Java development experience", "5-8 years", "Experience: 7+ Years".
YEARS_NEAR_RE = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:[-–—]|to)?\s*(\d{1,2})?\s*\+?\s*years?\b(.{0,60})", re.I | re.S)
YEARS_AFTER_RE = re.compile(r"experience\W{0,8}(\d{1,2})\s*\+?\s*(?:[-–—]\s*(\d{1,2}))?\s*\+?\s*years?", re.I)
UNPAID_RE = re.compile(r"(unpaid|volunteer|no pay\b|commission[- ]only|equity[- ]only|for (?:course )?credit)", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
HEADLINE_COMPANY_RE = re.compile(r"(?:\bat\b|@)\s+(.+?)(?:\s+[|·•–-]\s+|\s*[,(]|$)", re.I)
SOCIAL_HOSTS = ("linkedin.com", "x.com", "twitter.com", "lnkd.in")
PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
BLOB_RE = re.compile(r"(?:^|\n)([0-9a-f]+):T([0-9a-f]+),")


# ---- Reading the board ----------------------------------------------------------------------------------------------
def flight_stream(html):
    """The page's server data: Next.js sends it as a list of string chunks, joined here and decoded."""
    return "".join(json.loads(m.group(1)) for m in PUSH_RE.finditer(html or ""))


def parse_posts(html):
    """Post dicts found in one board page. The long post text is sent as a separate text blob that the post refers to
    as "$<id>"; it is put back into `content`. An unreadable page gives []."""
    stream = flight_stream(html)
    blobs = {}
    for m in BLOB_RE.finditer(stream):
        size = int(m.group(2), 16)
        blobs[m.group(1)] = stream[m.end():m.end() + size].encode("utf-8")[:size].decode("utf-8", errors="ignore")
    posts, seen = [], set()
    decoder = json.JSONDecoder()
    for m in re.finditer(r'"post"\s*:\s*\{', stream):
        try:
            post, _ = decoder.raw_decode(stream, m.end() - 1)
        except ValueError:
            continue
        if not isinstance(post, dict) or not post.get("post_url") or post.get("id") in seen:
            continue
        seen.add(post.get("id"))
        content = post.get("content")
        if isinstance(content, str) and re.fullmatch(r"\$[0-9a-f]+", content):
            content = blobs.get(content[1:], "")
        post["content"] = content if isinstance(content, str) else ""
        posts.append(post)
    return posts


def board_query(category, settings, page):
    params = {"role": category, "source": "linkedin", "sort": "recent", "time": settings["time"]}
    if settings["board_location"]:
        params["location"] = settings["board_location"]
    if page > 1:
        params["page"] = str(page)
    return BOARD_URL + "?" + urllib.parse.urlencode(params)


def fetch_page(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
        return response.read(12_000_000).decode("utf-8", errors="replace")


# ---- The person's settings ---------------------------------------------------------------------------------------------
def post_settings(config):
    """The person's filters: the job finder's (roles, excluded titles, location, skipped companies) plus
    "Post categories", "Post max age hours", "Post max pages", "Post board location" and "Finder max years"."""
    s = jf.settings_from_config(config)
    s["categories"] = [BOARD_CATEGORIES[c] for c in jf._words(config.get("post categories") or DEFAULT_CATEGORIES)
                       if c in BOARD_CATEGORIES] or ["Engineering"]
    try:
        hours = float(re.search(r"\d+(\.\d+)?", config.get("post max age hours", "") or "").group())
    except (AttributeError, ValueError):
        hours = DEFAULT_MAX_AGE_HOURS
    s["max_age_hours"] = hours
    s["time"] = "24h" if hours <= 24 else ("week" if hours <= 24 * 7 else ("month" if hours <= 24 * 30 else "any"))
    try:
        s["max_pages"] = max(1, min(15, int(re.search(r"\d+", config.get("post max pages", "") or "").group())))
    except (AttributeError, ValueError):
        s["max_pages"] = DEFAULT_MAX_PAGES
    try:
        s["max_years"] = int(re.search(r"\d+", config.get("finder max years", "") or "").group())
    except (AttributeError, ValueError):
        s["max_years"] = jf.MAX_YEARS_ALLOWED
    board_loc = config.get("post board location")
    s["board_location"] = (board_loc if board_loc is not None else ("United States" if s["us_only"] else "")).strip()
    return s


# ---- Judging one post --------------------------------------------------------------------------------------------------
def company_from_post(post):
    """The company the poster works for: the board's company field, else the company named in the poster's headline
    ("Engineer at Acme | Hiring" gives Acme). Empty when it cannot be told."""
    name = (post.get("company_name") or "").strip()
    if name:
        return name
    m = HEADLINE_COMPANY_RE.search(post.get("author_headline") or "")
    return m.group(1).strip(" .") if m else ""


def years_needed(text):
    """The most years of experience the post asks for (the low end of a range), or 0. A year count counts only when it
    is tied to experience, so "founded 10 years ago" does not."""
    need = 0
    for m in YEARS_NEAR_RE.finditer(text or ""):
        if re.search(r"experience|exp\b|background|hands-on", m.group(3) or "", re.I) and int(m.group(1)) <= 15:
            need = max(need, int(m.group(1)))
    for m in YEARS_AFTER_RE.finditer(text or ""):
        if int(m.group(1)) <= 15:
            need = max(need, int(m.group(1)))
    return need


def pick_role(post, settings):
    """The role this post hires for, read from the post itself. The board's role_title is used when it fits the person's
    roles; otherwise a short line of the post that names a fitting role (a post with several roles gives the first)."""
    title = (post.get("role_title") or "").strip(" !.:-")
    if title and not NOT_TITLE_RE.search(title) and jf.title_ok(title, settings):
        return title
    if title and settings["exclude_re"] and settings["exclude_re"].search(title):
        return ""  # the board says senior, lead, QA...: unclear or not for this person, never guessed from another line
    for line in (post.get("content") or "").splitlines()[:25]:
        line = HIRING_PREFIX_RE.sub("", re.sub(r"^[\W_]+|[\W_]+$", "", line)).strip(" :-–")
        if 4 <= len(line) <= 90 and not NOT_TITLE_RE.search(line) and jf.title_ok(line, settings):
            return line
    return ""


def apply_link(post):
    """The first link in the post that is not LinkedIn or X itself (usually the company's job page)."""
    for url in URL_RE.findall(post.get("content") or ""):
        url = url.rstrip(".,;:")
        host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
        if not host.endswith(SOCIAL_HOSTS):
            return url
    return ""


def clean_profile(url):
    """A poster's public profile link without the tracking part, or '' when it is not a linkedin.com profile."""
    m = re.match(r"(https?://(?:[a-z0-9-]+\.)?linkedin\.com/in/[^/?#\s]+)", url or "", re.I)
    return m.group(1) if m else ""


def judge(post, settings, now):
    """Returns (kept_dict or None, reason). `reason` names why a post was dropped (counted in the report)."""
    posted = jf._iso(post.get("posted_at"))
    if not posted or posted > now + timedelta(hours=2):
        return None, "no post date"
    text = re.sub(r"[ \t]+", " ", post.get("content") or "")
    if (post.get("source_platform") or "linkedin") != "linkedin" or (post.get("author_type") or "person") != "person":
        return None, "not a person on LinkedIn"
    company = company_from_post(post)
    headline = post.get("author_headline") or ""
    if AGENCY_RE.search(headline) or AGENCY_RE.search(company) or RECRUITING_NAME_RE.search(company):
        return None, "agency, staffing or consulting firm"
    if not jf.company_ok(company, settings) or jf.DEFENSE_RE.search(company):
        return None, "skipped or defense company"
    role = pick_role(post, settings)
    if not role:
        return None, "role does not fit"
    loc = " ".join(str(post.get(k) or "") for k in ("location_raw", "location_city", "location_region", "location_country"))
    if not jf.location_ok(loc, bool(post.get("is_remote")), settings) or (
            settings["us_only"] and jf.NON_US.search(re.sub(r"\bnew mexico\b", "", text[:500], flags=re.I))):
        return None, "outside the location"
    if UNPAID_RE.search(text[:3000]):
        return None, "unpaid"
    if CONTRACT_RE.search(text[:4000]):
        return None, "contract or agency posting"
    if years_needed(text) > settings["max_years"]:
        return None, f"needs more than {settings['max_years']} years"
    reasons = jf.screen_text(text, role, company, settings["max_years"])
    if reasons:
        return None, reasons[0]
    return {"post": post, "company": company, "role": role, "posted": posted, "location": loc.strip()}, ""


# ---- The whole refresh -------------------------------------------------------------------------------------------------
def find_posts(settings, seen_urls, seen_pairs, now=None, fetch=None, since=None):
    """Returns (kept, report). `seen_urls` are job_finder._url_key values and `seen_pairs` are (company, role) pairs
    already known. `since` widens the window after a long break (a datetime, at most 7 days back)."""
    now = now or datetime.now(timezone.utc)
    fetch = fetch or fetch_page
    cutoff = now - timedelta(hours=settings["max_age_hours"])
    if since and since < cutoff:
        cutoff = max(since, now - timedelta(days=7))
    report = {"pages": 0, "failed": 0, "seen_posts": 0, "fresh": 0, "failed_pages": [], "screened_out": {}}
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS

    def read_category(category):
        """Pages of one category, newest first, until a page is empty, all old, or the page cap is reached."""
        got, failures = [], []
        for page in range(1, settings["max_pages"] + 1):
            if time.monotonic() > deadline:
                failures.append(f"{category} p{page} (timed out)")
                break
            try:
                posts = parse_posts(fetch(board_query(category, settings, page)))
            except Exception as e:
                failures.append(f"{category} p{page} ({type(e).__name__})")
                break
            if not posts:
                break
            got.append(posts)
            dates = [jf._iso(p.get("posted_at")) for p in posts]
            if all(d and d < cutoff for d in dates):
                break  # newest first: everything after this page is older still
        return got, failures

    raw = []
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        futures = {pool.submit(read_category, c): c for c in settings["categories"]}
        try:
            for future in as_completed(futures, timeout=max(5, deadline - time.monotonic() + 10)):
                pages, failures = future.result()
                report["pages"] += len(pages)
                report["failed"] += len(failures)
                report["failed_pages"].extend(failures)
                for posts in pages:
                    raw.extend(posts)
        except Exception:  # time budget used up: keep what arrived
            late = [futures[f] for f in futures if not f.done()]
            report["failed"] += len(late)
            report["failed_pages"].extend(f"{c} (timed out)" for c in late)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    kept, seen_now, ids = [], set(), set()
    for post in raw:
        if post.get("id") in ids:
            continue
        ids.add(post.get("id"))
        report["seen_posts"] += 1
        posted = jf._iso(post.get("posted_at"))
        if not posted or posted < cutoff:
            continue
        item, reason = judge(post, settings, now)
        if not item:
            report["screened_out"][reason] = report["screened_out"].get(reason, 0) + 1
            continue
        key, pairs = jf._url_key(post["post_url"]), (jf.pair_keys(item["company"], item["role"]) if item["company"] else set())
        if key in seen_urls or key in seen_now or (pairs & seen_pairs) or (pairs & seen_now):
            report["already_known"] = report.get("already_known", 0) + 1
            continue
        seen_now.add(key)
        seen_now.update(pairs)
        kept.append(item)
    # Entry-level wording first, then the newest.
    kept.sort(key=lambda i: (not jf.ENTRY.search(i["role"] + " " + i["post"].get("content", "")[:400]), -i["posted"].timestamp()))
    report["fresh"] = len(kept)
    return kept[:MAX_NEW_PER_REFRESH], report


def to_lead_rows(items, stamp, columns, now=None):
    """Lead rows (lists in `columns` order) for append_leads. Type POST."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for i in items:
        post, text = i["post"], i["post"].get("content", "")
        hours = max(0, int((now - i["posted"]).total_seconds() // 3600))
        age = "under an hour ago" if hours < 1 else (f"{hours} hours ago" if hours < 48 else f"{hours // 24} days ago")
        entry = bool(jf.ENTRY.search(i["role"] + " " + text[:600]))
        email = EMAIL_RE.search(text)
        values = {
            "Saved": stamp, "Type": "POST", "Company": i["company"], "Role": i["role"], "Location": i["location"],
            "URL": post["post_url"], "Posted": i["posted"].astimezone().strftime("%Y-%m-%d %H:%M"),
            "Experience level": "Entry level" if entry else "",
            "Description": text.strip()[:6000],
            "Contact name": post.get("author_name") or "", "Contact title": post.get("author_headline") or "",
            "Contact LinkedIn": clean_profile(post.get("author_url")), "Contact email": email.group() if email else "",
            "Why relevant": (f"Post finder: posted {age} on LinkedIn" + (f" by someone at {i['company']}" if i["company"] else " (company not stated in the poster's headline: check it)") + "; the role fits your roles. "
                             "Checked from the post text: no clearance, citizenship or US-person wording, not an agency, within your years of experience."),
            "Job link": apply_link(post), "Notes": "Post finder (jobboardpage.com)",
        }
        rows.append([values.get(c, "") for c in columns])
    return rows
