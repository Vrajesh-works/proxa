"""Tests for post_finder.py. Run from the os folder: python -m unittest test_post_finder"""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_finder as jf  # noqa: E402
import post_finder as pf  # noqa: E402

NOW = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)
COLUMNS = ["Saved", "Type", "Company", "Role", "Location", "URL", "Posted", "Experience level", "Description",
           "Contact name", "Contact title", "Contact LinkedIn", "Contact email", "Why relevant", "Job link", "Draft message", "Notes"]


def post(**over):
    base = {
        "id": "p1", "post_url": "https://www.linkedin.com/posts/jane-doe_hiring-activity-1-AAAA", "source_platform": "linkedin",
        "author_type": "person", "author_name": "Jane Doe", "author_headline": "Engineering Manager at Acme Robotics | Hiring",
        "author_url": "https://www.linkedin.com/in/jane-doe?miniProfileUrn=urn%3Ali%3Afsd_profile%3AX", "role_title": "Software Engineer I",
        "location_raw": "Austin, TX", "is_remote": False, "company_name": None,
        "posted_at": (NOW - timedelta(hours=5)).isoformat(),
        "content": "We're hiring a Software Engineer I at Acme Robotics in Austin, TX.\n0-2 years of experience. Apply: https://acme.example/jobs/42 or email jane@acme.example",
    }
    base.update(over)
    return base


def settings(**cfg):
    return pf.post_settings({k.lower(): v for k, v in cfg.items()})


def page_html(posts, blobs=None):
    """A board page the way Next.js sends it: string chunks of 'id:json' lines, long text as separate T blobs."""
    lines = []
    for p in posts:
        lines.append(f'15:["$","$L13","{p["id"]}",' + json.dumps({"post": p, "canSave": False}) + "]\n")
    chunks = ["".join(lines)]
    for ref, text in (blobs or {}).items():
        chunks.append(f"{ref}:T{len(text.encode('utf-8')):x},")
        chunks.append(text)
    return "".join(f"<script>self.__next_f.push([1,{json.dumps(c)}])</script>" for c in chunks)


class ParseBoard(unittest.TestCase):
    def test_reads_posts_and_restores_long_text_blobs(self):
        text = "\U0001F6A8 NOW HIRING: Software Engineer I \U0001F6A8\n0-2 years. Austin, TX"
        html = page_html([post(content="$2d"), post(id="p2", content="short text")], {"2d": text})
        got = pf.parse_posts(html)
        self.assertEqual([p["id"] for p in got], ["p1", "p2"])
        self.assertEqual(got[0]["content"], text)
        self.assertEqual(got[1]["content"], "short text")

    def test_unreadable_page_gives_nothing(self):
        self.assertEqual(pf.parse_posts("<html>no data</html>"), [])
        self.assertEqual(pf.parse_posts(""), [])

    def test_same_post_twice_is_one(self):
        self.assertEqual(len(pf.parse_posts(page_html([post(), post()]))), 1)


class Judge(unittest.TestCase):
    def kept(self, **over):
        return pf.judge(post(**over), settings(), NOW)

    def test_in_house_entry_level_post_is_kept(self):
        item, reason = self.kept()
        self.assertEqual(reason, "")
        self.assertEqual((item["company"], item["role"]), ("Acme Robotics", "Software Engineer I"))

    def test_company_comes_from_the_headline_when_the_board_has_none(self):
        self.assertEqual(pf.company_from_post(post(author_headline="Recruiter @ Stripe | We are hiring")), "Stripe")
        self.assertEqual(pf.company_from_post(post(author_headline="Looking for work")), "")

    def test_unclear_company_is_kept_empty_not_guessed(self):
        item, reason = self.kept(author_headline="Open to work", company_name=None)
        self.assertEqual((reason, item["company"]), ("", ""))

    def test_agency_and_staffing_are_skipped(self):
        for headline in ("Technical Recruiter at Apex Staffing Solutions", "Talent Acquisition at Bright Consulting", "IT Recruiter at Foo Recruiting"):
            self.assertIn("agency", self.kept(author_headline=headline)[1], headline)

    def test_contract_wording_is_skipped(self):
        self.assertEqual(self.kept(content="Hiring Software Engineer I. W2 or C2C. Duration: 6+ months")[1], "contract or agency posting")

    def test_senior_and_years_requirements_are_skipped(self):
        self.assertEqual(self.kept(role_title="Senior Software Engineer", content="Software Engineer opening")[1], "role does not fit")
        for text in ("Software Engineer\nExperience: 7+ Years", "Software Engineer\n5-8 years of Java development experience",
                     "Software Engineer needing 4+ years of application development experience"):
            self.assertIn("more than 3 years", self.kept(role_title="Software Engineer", content=text)[1], text)

    def test_a_requirement_line_is_not_a_job_title(self):
        item, _ = self.kept(role_title="Strong React frontend development skills",
                            content="We are hiring.\nStrong React frontend development skills\nBackend Developer\n0-1 years")
        self.assertEqual(item["role"], "Backend Developer")

    def test_non_us_clearance_unpaid_and_defense_are_skipped(self):
        self.assertEqual(self.kept(location_raw="Bengaluru, India", content="Software Engineer I in Bengaluru, India")[1], "outside the location")
        self.assertEqual(self.kept(content="Software Engineer I. Active secret clearance required.")[1], "clearance")
        self.assertEqual(self.kept(content="Software Engineer I, unpaid internship credit")[1], "unpaid")
        self.assertEqual(self.kept(author_headline="Engineer at Lockheed Martin")[1], "skipped or defense company")

    def test_company_pages_and_x_posts_are_not_people(self):
        self.assertEqual(self.kept(author_type="company")[1], "not a person on LinkedIn")
        self.assertEqual(self.kept(source_platform="x")[1], "not a person on LinkedIn")

    def test_a_missing_date_is_never_shown(self):
        self.assertEqual(self.kept(posted_at=None)[1], "no post date")

    def test_new_mexico_is_not_mexico(self):
        self.assertEqual(self.kept(location_raw="Albuquerque, New Mexico", content="Software Engineer I in Albuquerque, New Mexico")[1], "")


class YearsNeeded(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(pf.years_needed("0-2 years of experience"), 0)
        self.assertEqual(pf.years_needed("3+ years experience in Go"), 3)
        self.assertEqual(pf.years_needed("Experience: 7+ Years"), 7)
        self.assertEqual(pf.years_needed("We were founded 10 years ago and love dogs"), 0)


class PersonalFilters(unittest.TestCase):
    def test_every_filter_comes_from_the_persons_config(self):
        nurse = settings(**{"Finder roles": "registered nurse, rn", "Finder exclude titles": "manager", "Finder max years": "5",
                            "Post categories": "Healthcare", "Post max age hours": "24", "Finder location": ""})
        self.assertEqual(nurse["categories"], ["Healthcare"])
        self.assertEqual((nurse["time"], nurse["max_years"], nurse["board_location"]), ("24h", 5, ""))
        item, _ = pf.judge(post(role_title="Registered Nurse", author_headline="Director at City Hospital", location_raw="Leeds, UK",
                                content="Registered Nurse needed. 4 years of experience."), nurse, NOW)
        self.assertEqual(item["role"], "Registered Nurse")
        self.assertIsNone(pf.judge(post(), nurse, NOW)[0])  # a software role does not fit this person

    def test_defaults_serve_a_software_engineer(self):
        s = settings()
        self.assertEqual(s["categories"], ["Engineering", "Frontend", "Backend", "DevOps"])
        self.assertEqual((s["time"], s["max_years"], s["board_location"]), ("week", 3, "United States"))

    def test_unknown_categories_are_ignored(self):
        self.assertEqual(settings(**{"Post categories": "Wizardry, devops"})["categories"], ["DevOps"])


class FindPosts(unittest.TestCase):
    def fetch_for(self, pages):
        calls = []

        def fetch(url):
            calls.append(url)
            n = int(url.split("page=")[1].split("&")[0]) if "page=" in url else 1
            return page_html(pages.get(n, []))
        fetch.calls = calls
        return fetch

    def test_new_posts_are_kept_known_and_old_ones_are_not(self):
        fresh = post()
        known = post(id="p2", post_url="https://www.linkedin.com/posts/x-2", content="Software Engineer I at Beta. 0-1 years")
        old = post(id="p3", post_url="https://www.linkedin.com/posts/x-3", posted_at=(NOW - timedelta(days=9)).isoformat())
        s = settings(**{"Post categories": "Engineering"})
        kept, report = pf.find_posts(s, {jf._url_key(known["post_url"])}, set(), now=NOW, fetch=self.fetch_for({1: [fresh, known, old]}))
        self.assertEqual([k["post"]["id"] for k in kept], ["p1"])
        self.assertEqual((report["fresh"], report["already_known"]), (1, 1))

    def test_a_post_already_in_the_tracker_by_company_and_role_is_known(self):
        s = settings(**{"Post categories": "Engineering"})
        kept, _ = pf.find_posts(s, set(), jf.pair_keys("Acme Robotics", "Software Engineer I"), now=NOW, fetch=self.fetch_for({1: [post()]}))
        self.assertEqual(kept, [])

    def test_a_failed_page_is_counted_not_fatal(self):
        def broken(url):
            raise OSError("offline")
        kept, report = pf.find_posts(settings(), set(), set(), now=NOW, fetch=broken)
        self.assertEqual((kept, report["pages"], report["failed"] >= 1), ([], 0, True))

    def test_paging_stops_when_a_page_is_all_old(self):
        old = [post(id=f"o{i}", post_url=f"https://www.linkedin.com/posts/o{i}", posted_at=(NOW - timedelta(days=30)).isoformat()) for i in range(3)]
        fetch = self.fetch_for({1: old, 2: [post()]})
        pf.find_posts(settings(**{"Post categories": "Engineering"}), set(), set(), now=NOW, fetch=fetch)
        self.assertEqual(len(fetch.calls), 1)

    def test_the_board_url_carries_the_persons_filters(self):
        s = settings(**{"Post categories": "Backend", "Post max age hours": "24"})
        url = pf.board_query("Backend", s, 2)
        for part in ("role=Backend", "source=linkedin", "time=24h", "location=United+States", "page=2", "sort=recent"):
            self.assertIn(part, url)


class LeadRows(unittest.TestCase):
    def test_row_has_poster_email_apply_link_and_clean_profile(self):
        item, _ = pf.judge(post(), settings(), NOW)
        row = dict(zip(COLUMNS, pf.to_lead_rows([item], "2026-12-03 13:00", COLUMNS, now=NOW)[0]))
        self.assertEqual((row["Type"], row["Company"], row["Role"], row["Experience level"]), ("POST", "Acme Robotics", "Software Engineer I", "Entry level"))
        self.assertEqual(row["Contact LinkedIn"], "https://www.linkedin.com/in/jane-doe")
        self.assertEqual((row["Contact email"], row["Job link"]), ("jane@acme.example", "https://acme.example/jobs/42"))
        self.assertIn("5 hours ago", row["Why relevant"])

    def test_missing_email_and_link_stay_empty(self):
        item, _ = pf.judge(post(content="Software Engineer I at Acme Robotics. 0-2 years."), settings(), NOW)
        row = dict(zip(COLUMNS, pf.to_lead_rows([item], "t", COLUMNS, now=NOW)[0]))
        self.assertEqual((row["Contact email"], row["Job link"]), ("", ""))


if __name__ == "__main__":
    unittest.main()
