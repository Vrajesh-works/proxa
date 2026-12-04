"""Tests for job_finder.py (no network): python -m unittest os/test_job_finder.py from the JobHunt root."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_finder as jf  # noqa: E402

NOW = datetime(2026, 11, 28, 18, 0, tzinfo=timezone.utc)
CONFIG = {"never apply to": "ML Engineer, Data Engineer"}


def job(title, company="Acme", location="Boston, MA", hours=3.0, url=None, remote=False, source="Greenhouse"):
    return {"company": company, "title": title, "location": location, "remote": remote, "source": source,
            "url": url or f"https://boards.greenhouse.io/acme/jobs/{abs(hash((title, company, location)))}",
            "posted": NOW - timedelta(hours=hours) if hours is not None else None}


CLEAN_TEXT = "You will build web services with a small team. A bachelor's degree is preferred. Benefits include health cover."


def run(jobs, config=None, urls=(), pairs=(), since=None, text=CLEAN_TEXT):
    """find_jobs with no network: the job description is a fixed clean text (a job whose text cannot be read is dropped)."""
    settings = jf.settings_from_config(config or CONFIG)
    fetchers = {"greenhouse": lambda token: jobs}
    original = jf.fetch_description
    jf.fetch_description = lambda j: text
    try:
        found, report = jf.find_jobs(settings, ["greenhouse:acme"], set(urls), set(pairs), now=NOW, fetchers=fetchers,
                                     simplify=lambda: [], since=since)
    finally:
        jf.fetch_description = original
    return found, report


class TitleAndLocation(unittest.TestCase):
    def test_keeps_entry_software_roles(self):
        found, _ = run([job("Software Engineer I"), job("New Grad Software Engineer"), job("Backend Developer")])
        self.assertEqual(len(found), 3)

    def test_drops_senior_never_apply_and_non_software(self):
        titles = ["Senior Software Engineer", "Staff Software Engineer", "Machine Learning Engineer", "Data Engineer",
                  "Software Quality Engineer", "Software Engineer Intern", "Account Executive", "Engineering Manager"]
        found, _ = run([job(t) for t in titles])
        self.assertEqual(found, [])

    def test_person_config_changes_the_roles(self):
        config = {"finder roles": "nurse, registered nurse", "finder exclude titles": "manager"}
        found, _ = run([job("Registered Nurse"), job("Software Engineer I")], config=config)
        self.assertEqual([j["title"] for j in found], ["Registered Nurse"])

    def test_us_only(self):
        found, _ = run([job("Software Engineer", location="Toronto, Canada"), job("Software Engineer", location="London, UK"),
                        job("Software Engineer", location="New York, NY"), job("Software Developer", location="Remote - US"),
                        job("Backend Engineer", location="", remote=False)])
        self.assertEqual({j["location"] for j in found}, {"New York, NY", "Remote - US"})

    def test_skip_company_list(self):
        found, _ = run([job("Software Engineer", company="Palantir Technologies"), job("Software Engineer", company="Epic")])
        self.assertEqual(found, [])


class LocationAndDescriptionEdges(unittest.TestCase):
    def test_new_mexico_is_us_but_mexico_is_not(self):
        s = jf.settings_from_config({})
        self.assertTrue(jf.location_ok("Albuquerque, New Mexico", False, s))
        self.assertFalse(jf.location_ok("Mexico City, Mexico", False, s))

    def test_blank_description_counts_as_missing(self):
        # a feed that sends only whitespace must not be shown as "Description checked"
        j = {"desc": "   ", "url": ""}
        self.assertEqual(jf.fetch_description(j), "")

    def test_failed_feeds_are_named_and_the_run_does_not_hang(self):
        def boom(token):
            raise OSError("down")
        s = jf.settings_from_config({"finder sources": "greenhouse"})  # no simplify: the test must not touch the network
        _, report = jf.find_jobs(s, ["greenhouse:acme"], set(), set(), fetchers={"greenhouse": boom})
        self.assertEqual(report["boards"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertIn("greenhouse:acme", report["failed_boards"][0])


class Dates(unittest.TestCase):
    def test_no_employer_date_is_never_new(self):
        found, _ = run([job("Software Engineer", hours=None)])
        self.assertEqual(found, [])

    def test_old_job_dropped_and_window_widens_after_a_break(self):
        old = job("Software Engineer", hours=60)
        self.assertEqual(run([old])[0], [])
        found, _ = run([old], since=NOW - timedelta(days=4))
        self.assertEqual(len(found), 1)

    def test_future_date_dropped(self):
        found, _ = run([job("Software Engineer", hours=-10)])
        self.assertEqual(found, [])


class Duplicates(unittest.TestCase):
    def test_known_url_and_company_title_pair_are_skipped(self):
        a = job("Software Engineer", url="https://boards.greenhouse.io/acme/jobs/1?gh_src=x")
        b = job("Backend Engineer", url="https://boards.greenhouse.io/acme/jobs/2")
        found, _ = run([a, b], urls={jf._url_key("https://boards.greenhouse.io/acme/jobs/1")},
                       pairs={(jf._norm("Acme"), jf._norm("Backend Engineer"))})
        self.assertEqual(found, [])

    def test_same_job_twice_in_one_run(self):
        a = job("Software Engineer", url="https://x.example/jobs/1")
        found, _ = run([a, dict(a)])
        self.assertEqual(len(found), 1)

    def test_entry_level_ranks_first(self):
        found, _ = run([job("Software Engineer", hours=1), job("New Grad Software Engineer", hours=20)])
        self.assertEqual(found[0]["title"], "New Grad Software Engineer")


class BoardsAndRows(unittest.TestCase):
    def test_boards_found_in_history(self):
        text = "https://job-boards.greenhouse.io/liftoff/jobs/1 https://jobs.ashbyhq.com/evenup/abc https://jobs.lever.co/spotify/9 https://my.greenhouse.io/jobs/oddball/1"
        found = jf.boards_from_text(text)
        self.assertTrue({"greenhouse:liftoff", "ashby:evenup", "lever:spotify", "greenhouse:oddball"} <= found)

    def test_extra_board_file_ignores_bad_lines(self):
        boards = jf.known_boards([], "greenhouse:mycompany\nnot a board\nlever:other")
        self.assertIn("greenhouse:mycompany", boards)
        self.assertIn("lever:other", boards)
        self.assertNotIn("not a board", boards)

    def test_failed_feed_does_not_stop_the_run(self):
        def boom(token):
            raise RuntimeError("down")
        settings = jf.settings_from_config(CONFIG)
        original = jf.fetch_description
        jf.fetch_description = lambda j: CLEAN_TEXT
        try:
            found, report = jf.find_jobs(settings, ["greenhouse:a", "lever:b"], set(), set(), now=NOW,
                                         fetchers={"greenhouse": boom, "lever": lambda t: [job("Software Engineer")]}, simplify=lambda: [])
        finally:
            jf.fetch_description = original
        # boards counts every feed that answered: the lever board and the Simplify list
        self.assertEqual((len(found), report["failed"], report["boards"]), (1, 1, 2))

    def test_lead_rows_use_finder_type_and_all_columns(self):
        columns = ["Saved", "Type", "Company", "Role", "Location", "URL", "Posted", "Experience level", "Description",
                   "Contact name", "Contact title", "Contact LinkedIn", "Contact email", "Why relevant", "Job link", "Draft message", "Notes"]
        found, _ = run([job("New Grad Software Engineer")])
        rows = jf.to_lead_rows(found, jf.settings_from_config(CONFIG), "2026-11-28 13:00", columns, now=NOW)
        self.assertEqual(len(rows[0]), len(columns))
        row = dict(zip(columns, rows[0]))
        self.assertEqual((row["Type"], row["Experience level"], row["Notes"]), ("FINDER", "Entry level", "Finder"))
        self.assertNotIn("\u2014", "".join(rows[0]))


class DefenseEmployerTests(unittest.TestCase):
    def test_listed_defense_employers_are_blocked(self):
        for name in ("SpaceX", "Anduril Industries", "RTX", "Northrop Grumman", "General Dynamics Mission Systems",
                     "Honeywell Aerospace", "L3Harris Technologies", "Riverside Research", "Parsons",
                     "Intuitive Research and Technology Corporation", "Booz Allen Hamilton", "Rocket Lab Corporation",
                     "The Aerospace Corporation", "Lockheed Martin", "Boeing", "Sigma Defense", "Draper"):
            self.assertTrue(jf.is_defense_company(name), name)

    def test_normal_employers_are_not_blocked(self):
        for name in ("Stripe", "Reddit", "eBay", "Robinhood", "Affirm", "OpenAI", "Substack", "Honeywell", "Strava",
                     "Streamline", "Coinbase", "Datadog"):
            self.assertFalse(jf.is_defense_company(name), name)


if __name__ == "__main__":
    unittest.main()
