"""Tests for Proxa Manual (os/manual_api.py and its routes in os/server.py).

Run: cd os && python3 -m unittest test_manual_api
Every test builds a throwaway Proxa folder with synthetic data and calls tools/jh.py with --root on it, so no personal
file is read or written and no routine runs.
"""
import base64
import csv
import http.client
import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manual_api  # noqa: E402
import jh  # noqa: E402  (manual_api puts tools/ on sys.path)

CONFIG = "# Config\n- Resume PDF file name: Test_Resume.pdf\n- Resume review before applying: Yes\n"
PDF = b"%PDF-1.5 test resume"
TODAY = datetime.now().strftime("%Y-%m-%d")


def job(**kw):
    body = {"company": "Acme", "title": "Software Engineer", "apply_url": "https://careers-acme.icims.com/jobs/22412/software-engineer/job",
            "applied_at": f"{TODAY}T09:30:00", "status": "APPLIED"}
    body.update(kw)
    return body


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "profile").mkdir()
        (self.root / "profile" / "config.md").write_text(CONFIG, encoding="utf-8")
        self.p = jh.paths(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, payload):
        return manual_api.handle_post(self.root, payload)

    def tracker_rows(self):
        path = self.root / "tracker.csv"
        if not path.exists():
            return []
        return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))

    def manual_folders(self):
        d = self.root / "application-manual"
        return sorted(f for f in d.iterdir() if f.is_dir()) if d.is_dir() else []

    def log_lines(self):
        path = self.root / "manual_applied.jsonl"
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def nothing_written(self):
        self.assertEqual(self.tracker_rows(), [])
        self.assertEqual(self.manual_folders(), [])
        self.assertEqual(self.log_lines(), [])


class TokenTests(Base):
    def test_ensure_token_creates_a_private_random_file_once(self):
        manual_api.ensure_token(self.root)
        path = self.root / "profile" / "manual_api_token.txt"
        token = path.read_text(encoding="utf-8").strip()
        self.assertGreaterEqual(len(token), 43)  # secrets.token_urlsafe(32)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        manual_api.ensure_token(self.root)
        self.assertEqual(path.read_text(encoding="utf-8").strip(), token)

    def test_token_ok_only_for_the_exact_token(self):
        manual_api.ensure_token(self.root)
        token = (self.root / "profile" / "manual_api_token.txt").read_text(encoding="utf-8").strip()
        self.assertTrue(manual_api.token_ok(self.root, token))
        self.assertFalse(manual_api.token_ok(self.root, token + "x"))
        self.assertFalse(manual_api.token_ok(self.root, token[:-1]))
        self.assertFalse(manual_api.token_ok(self.root, ""))
        self.assertFalse(manual_api.token_ok(self.root, None))
        self.assertFalse(manual_api.token_ok(self.root, "t\u00f6ken"))  # non ASCII must not raise

    def test_no_token_file_means_nobody_gets_in(self):
        self.assertFalse(manual_api.token_ok(self.root, "anything"))
        self.assertFalse(manual_api.token_ok(self.root, ""))


class BodyTests(Base):
    def bad(self, payload, text):
        code, out = self.post(payload)
        self.assertEqual(code, 400, out)
        self.assertFalse(out["ok"])
        self.assertIn(text, out["error"])
        self.nothing_written()

    def test_required_fields(self):
        for field in ("company", "title", "apply_url", "applied_at", "status"):
            body = job()
            del body[field]
            self.bad(body, field)

    def test_bad_values(self):
        self.bad(job(status="DONE"), "status")
        self.bad(job(apply_url="not a link"), "apply_url")
        self.bad(job(source_url="ftp://x.example.com/a"), "source_url")
        self.bad(job(applied_at="yesterday"), "applied_at")
        self.bad(job(company_aliases="Cotiviti"), "company_aliases")
        self.bad(job(resume_pdf_base64="***not base64***"), "base64")
        self.bad(job(resume_pdf_base64=base64.b64encode(b"hello world").decode()), "not a PDF")
        self.bad(job(files=["resume.tex"]), "files")
        self.bad([job()], "job object")
        self.bad({"jobs": []}, "jobs")
        self.bad({"jobs": "x"}, "jobs")

    def test_file_names_are_checked(self):
        for name in ("../evil.txt", "a/b.txt", "review.md", "manual.json", "claim.json", ".hidden", "resume.pdf", "x" * 200):
            self.bad(job(files={name: "text"}), "files")
        self.bad(job(files={"jd.txt": 5}), "files")

    def test_pdf_over_5mb_is_413(self):
        big = base64.b64encode(b"%PDF" + b"0" * (5 * 1024 * 1024 + 10)).decode()
        code, out = self.post(job(resume_pdf_base64=big))
        self.assertEqual(code, 413, out)
        self.nothing_written()

    def test_dashes_are_cleaned_from_text(self):
        code, out = self.post(job(fit="Strong match \u2014 backend", notes="a \u2013 b"))
        self.assertEqual(code, 200, out)
        row = self.tracker_rows()[0]
        self.assertNotIn("\u2014", row["Fit summary"] + row["Notes"])
        self.assertNotIn("\u2013", row["Fit summary"] + row["Notes"])


class RecordTests(Base):
    def test_applied_job_is_recorded_everywhere(self):
        body = job(company_aliases=["Acme Inc"], source_url="https://www.linkedin.com/jobs/view/4498622403/",
                   job_ids=["icims:22412", "li:4498622403"], location="Boston, MA", posted="2026-12-06", score="88",
                   fit="Matches the backend work", edits="none", notes="Referred by a friend",
                   confirmation="Thank you for applying to Acme",
                   resume_pdf_base64=base64.b64encode(PDF).decode(), files={"resume.tex": "\\documentclass{article}", "jd.txt": "Build things"})
        code, out = self.post(body)
        self.assertEqual(code, 200, out)
        self.assertTrue(out["ok"])
        self.assertFalse(out["duplicate"])
        self.assertTrue(out["folder"].startswith(f"application-manual/{TODAY}_Acme_Software-Engineer"), out)
        folder = self.root / out["folder"]
        self.assertTrue(folder.is_dir())
        review = jh.review_fields(folder)
        self.assertEqual(review["Status"], "APPLIED")
        self.assertEqual((review["Company"], review["Title"]), ("Acme", "Software Engineer"))
        self.assertEqual(review["URL"], body["apply_url"])
        self.assertEqual(review["Source page"], body["source_url"])
        self.assertEqual(review["Source"], "Manual (Windows)")
        self.assertIn(f"Manual: applied at {TODAY}T09:30:00", (folder / "review.md").read_text(encoding="utf-8"))
        self.assertEqual((folder / "Test_Resume.pdf").read_bytes(), PDF)
        self.assertEqual((folder / "jd.txt").read_text(encoding="utf-8"), "Build things")
        self.assertTrue((folder / "resume.tex").is_file())
        meta = json.loads((folder / "manual.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["company_aliases"], ["Acme Inc"])
        self.assertEqual(meta["job_ids"], ["icims:22412", "li:4498622403"])
        self.assertNotIn("resume_pdf_base64", meta)

        rows = self.tracker_rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["Company"], row["Title"], row["Status"], row["URL"]), ("Acme", "Software Engineer", "APPLIED", body["apply_url"]))
        self.assertEqual(row["Match score"], "88")
        self.assertEqual(row["Resume PDF"], f"{out['folder']}/Test_Resume.pdf")
        self.assertTrue(row["Notes"].startswith("Manual (Windows): applied by hand at"), row["Notes"])
        self.assertIn("Referred by a friend", row["Notes"])

        lines = self.log_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["company"], "Acme")
        self.assertEqual(lines[0]["apply_url"], body["apply_url"])
        self.assertEqual(lines[0]["source_url"], body["source_url"])
        self.assertEqual(lines[0]["job_ids"], ["icims:22412", "li:4498622403"])
        self.assertEqual((lines[0]["status"], lines[0]["folder"]), ("APPLIED", out["folder"]))
        self.assertIn("received_at", lines[0])

        notes = [e for e in jh.read_events(self.p) if e.get("type") == "note"]
        self.assertTrue(any(e.get("text", "").startswith("manual applied: Acme - Software Engineer (https://careers-acme") for e in notes), notes)

    def test_job_without_a_pdf_is_still_logged(self):
        code, out = self.post(job())
        self.assertEqual(code, 200, out)
        self.assertEqual(self.tracker_rows()[0]["Resume PDF"], "")

    def test_the_same_call_twice_writes_once(self):
        self.assertEqual(self.post(job())[0], 200)
        code, out = self.post(job())
        self.assertEqual(code, 200)
        self.assertEqual((out["ok"], out["duplicate"]), (True, True))
        self.assertIn("match", out)
        self.assertEqual(len(self.tracker_rows()), 1)
        self.assertEqual(len(self.manual_folders()), 1)
        self.assertEqual(len(self.log_lines()), 1)

    def test_same_job_in_another_shape_is_a_duplicate(self):
        self.post(job(source_url="https://www.linkedin.com/jobs/view/4498622403/", job_ids=["li:4498622403"]))
        for other in (
            job(title="Software Engineer (remote USA)", apply_url="https://elsewhere.example.com/q"),
            job(company="Acme Inc", title="Software Engineer, Boston, MA", apply_url="https://elsewhere.example.com/q"),
            job(company="Other", title="Other", apply_url="https://x.example.com/1",
                source_url="https://www.linkedin.com/jobs/search/?currentJobId=4498622403"),
            job(company="Other", title="Other", apply_url="https://x.example.com/1", job_ids=["icims:22412"]),
        ):
            code, out = self.post(other)
            self.assertEqual((code, out.get("duplicate")), (200, True), other)
        self.assertEqual(len(self.tracker_rows()), 1)
        self.assertEqual(len(self.manual_folders()), 1)

    def test_another_requisition_at_the_same_company_is_not_a_duplicate(self):
        jh.append_rows(self.p, [{"Run time": jh.stamp(), "Company": "Cotiviti", "Title": "Associate Software Engineer (remote USA)",
                                 "URL": "https://careers-cotiviti.icims.com/jobs/20757/associate-software-engineer/job",
                                 "Posted": "", "Match score": "", "Status": "APPLIED", "Fit summary": "", "Edits made": "",
                                 "Resume PDF": "", "Notes": ""}])
        body = job(company="Cotiviti", title="Associate Software Engineer",
                   apply_url="https://careers-cotiviti.icims.com/jobs/22412/associate-software-engineer/job",
                   source_url="https://www.linkedin.com/jobs/view/4498622403/", job_ids=["icims:22412", "li:4498622403"])
        code, out = self.post(body)
        self.assertEqual((code, out["duplicate"]), (200, False), out)
        self.assertEqual(len(self.tracker_rows()), 2)
        code, out = self.post(body)  # the same requisition again is a duplicate
        self.assertEqual((code, out["duplicate"]), (200, True), out)
        # no job id on the incoming side: company and title decide
        code, out = self.post(job(company="Cotiviti", title="Associate Software Engineer (remote USA)", apply_url="https://x.example.com/9"))
        self.assertTrue(out["duplicate"], out)

    def test_a_job_the_routine_already_applied_to_is_a_duplicate(self):
        jh.append_rows(self.p, [{"Run time": jh.stamp(), "Company": "Acme", "Title": "Software Engineer",
                                 "URL": "https://jobs.example.com/acme", "Posted": "", "Match score": "", "Status": "APPLIED",
                                 "Fit summary": "", "Edits made": "", "Resume PDF": "applications/x/r.pdf", "Notes": "Jobright: x"}])
        code, out = self.post(job(apply_url="https://other.example.com/apply"))
        self.assertEqual((code, out["duplicate"]), (200, True), out)
        self.assertEqual(len(self.tracker_rows()), 1)
        self.assertEqual(self.manual_folders(), [])
        self.assertEqual(self.log_lines(), [])

    def test_an_earlier_skip_does_not_block_a_manual_applied_report(self):
        jh.append_rows(self.p, [{"Run time": jh.stamp(), "Company": "Acme", "Title": "Software Engineer",
                                 "URL": "https://jobs.example.com/acme", "Posted": "", "Match score": "", "Status": "SKIPPED",
                                 "Fit summary": "too senior", "Edits made": "", "Resume PDF": "", "Notes": "Jobright: skipped"}])
        code, out = self.post(job())
        self.assertEqual((code, out["duplicate"]), (200, False), out)
        self.assertEqual([r["Status"] for r in self.tracker_rows()], ["SKIPPED", "APPLIED"])

    def test_company_aliases_from_the_body_and_the_alias_file(self):
        self.post(job(company="Structure Health", title="Data Engineer", company_aliases=["Cotiviti"], apply_url="https://a.example.com/1"))
        code, out = self.post(job(company="Cotiviti", title="Data Engineer", apply_url="https://b.example.com/2"))
        self.assertTrue(out["duplicate"], out)
        (self.root / "profile" / "company_aliases.txt").write_text("initech = initrode\n", encoding="utf-8")
        self.post(job(company="Initech", title="QA Engineer", apply_url="https://c.example.com/3"))
        code, out = self.post(job(company="Initrode", title="QA Engineer", apply_url="https://d.example.com/4"))
        self.assertTrue(out["duplicate"], out)
        self.assertEqual(len(self.tracker_rows()), 2)

    def test_liked_manual_and_skipped_statuses(self):
        code, out = self.post(job(status="liked-manual"))
        self.assertEqual((code, out["duplicate"]), (200, False), out)
        row = self.tracker_rows()[0]
        self.assertEqual(row["Status"], "LIKED-MANUAL")
        self.assertTrue(row["Notes"].startswith("FINISH YOURSELF - Why: "), row["Notes"])
        self.assertEqual(jh.review_fields(self.root / out["folder"])["Status"], "CLOSED")
        self.assertTrue(self.post(job(status="LIKED-MANUAL"))[1]["duplicate"])
        code, out = self.post(job(company="Skipco", title="Role", apply_url="https://s.example.com/1", status="SKIPPED"))
        self.assertEqual(code, 200, out)
        self.assertEqual(self.tracker_rows()[-1]["Status"], "SKIPPED")
        self.assertEqual(len(self.tracker_rows()), 2)

    def test_two_different_jobs_with_the_same_slug_get_separate_folders(self):
        a = self.post(job(apply_url="https://a.example.com/1", job_ids=["gh:111111"], company="Same", title="Role"))[1]
        b = self.post(job(apply_url="https://b.example.com/2", job_ids=["gh:222222"], company="Same", title="Role X"))[1]
        self.assertNotEqual(a["folder"], b["folder"])

    def test_jh_refusal_is_409_and_nothing_stays_behind(self):
        refused = SimpleNamespace(returncode=2, stdout="REFUSED logged 0 row(s), refused 1.\n1. REFUSED Acme - Software Engineer: nope", stderr="")
        with mock.patch.object(manual_api, "_run_jh", return_value=refused):
            code, out = self.post(job())
        self.assertEqual(code, 409, out)
        self.assertFalse(out["ok"])
        self.assertIn("REFUSED", out["error"])
        self.nothing_written()

    def test_batch(self):
        code, out = self.post({"jobs": [job(), job(company="Beta", title="Backend Engineer", apply_url="https://b.example.com/1"), job()]})
        self.assertEqual(code, 200, out)
        self.assertTrue(out["ok"])
        self.assertEqual([r["duplicate"] for r in out["results"]], [False, False, True])
        self.assertEqual(len(self.tracker_rows()), 2)

    def test_a_bad_job_in_a_batch_rejects_the_whole_batch_before_any_write(self):
        code, out = self.post({"jobs": [job(), job(company="")]})
        self.assertEqual(code, 400, out)
        self.assertIn("jobs[1]", out["error"])
        self.nothing_written()

    def test_batch_with_a_refusal_reports_each_job(self):
        refused = SimpleNamespace(returncode=2, stdout="REFUSED nope", stderr="")
        real = manual_api._run_jh
        calls = []

        def run(root, *args, **kw):
            calls.append(args[0])
            return refused if args[0] == "log" and len([c for c in calls if c == "log"]) == 2 else real(root, *args, **kw)
        with mock.patch.object(manual_api, "_run_jh", side_effect=run):
            code, out = self.post({"jobs": [job(), job(company="Beta", title="Backend Engineer", apply_url="https://b.example.com/1")]})
        self.assertEqual(code, 409, out)
        self.assertFalse(out["ok"])
        self.assertTrue(out["results"][0]["ok"])
        self.assertFalse(out["results"][1]["ok"])
        self.assertEqual(len(self.tracker_rows()), 1)


class ListTests(Base):
    def test_list_day_and_known_keys(self):
        self.post(job(source_url="https://www.linkedin.com/jobs/view/4498622403/", job_ids=["icims:22412"]))
        rows = manual_api.list_day(self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["company"], rows[0]["time"]), ("Acme", "09:30"))
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertEqual(manual_api.list_day(self.root, yesterday), [])
        self.post(job(company="Old", title="Old role", apply_url="https://old.example.com/1", applied_at=f"{yesterday}T18:05:00"))
        self.assertEqual([r["company"] for r in manual_api.list_day(self.root, yesterday)], ["Old"])
        self.assertEqual([r["company"] for r in manual_api.list_day(self.root)], ["Acme"])

        keys = manual_api.known_keys(self.root)
        self.assertTrue(manual_api.lead_matches(keys, "https://careers-acme.icims.com/jobs/22412/software-engineer/job?x=1"))  # by id
        self.assertTrue(manual_api.lead_matches(keys, "https://www.linkedin.com/jobs/search/?currentJobId=4498622403"))
        self.assertTrue(manual_api.lead_matches(keys, "https://old.example.com/1/"))
        self.assertFalse(manual_api.lead_matches(keys, "https://unrelated.example.com/9"))
        self.assertFalse(manual_api.lead_matches(keys, ""))


def request(port, method, path, body=None, headers=None, host="127.0.0.1:8765", raw_length=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    hdr = {"Host": host, **(headers or {})}
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        hdr["Content-Type"] = "application/json"
    if raw_length is not None:
        conn.putrequest(method, path, skip_host=True)
        for k, v in {**hdr, "Content-Length": str(raw_length)}.items():
            conn.putheader(k, v)
        conn.endheaders()
    else:
        conn.request(method, path, body=data, headers=hdr)
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    try:
        return res.status, json.loads(raw or b"{}")
    except ValueError:
        return res.status, raw


class HttpTests(Base):
    """The routes in os/server.py: token instead of Origin, host_ok kept, its own size limit."""

    def setUp(self):
        super().setUp()
        import server  # runs the add-ons loader but not main(): no routine starts
        self.server = server
        manual_api.ensure_token(self.root)
        self.token = (self.root / "profile" / "manual_api_token.txt").read_text(encoding="utf-8").strip()
        patcher = mock.patch.object(server, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.httpd = server.Server(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def auth(self, token=None):
        return {"X-Proxa-Token": self.token if token is None else token}

    def test_missing_or_wrong_token_is_401_and_writes_nothing(self):
        self.assertEqual(request(self.port, "POST", "/api/manual-applied", job())[0], 401)
        self.assertEqual(request(self.port, "POST", "/api/manual-applied", job(), self.auth("wrong"))[0], 401)
        self.assertEqual(request(self.port, "GET", "/api/manual-applied")[0], 401)
        self.assertEqual(request(self.port, "GET", "/api/manual-applied", headers=self.auth("wrong"))[0], 401)
        self.nothing_written()

    def test_valid_token_needs_no_origin_and_records_the_job(self):
        code, out = request(self.port, "POST", "/api/manual-applied", job(), self.auth())
        self.assertEqual(code, 200, out)
        self.assertEqual((out["ok"], out["duplicate"]), (True, False))
        code, again = request(self.port, "POST", "/api/manual-applied", job(), self.auth())
        self.assertEqual((code, again["duplicate"]), (200, True))
        self.assertEqual(len(self.tracker_rows()), 1)
        code, listed = request(self.port, "GET", f"/api/manual-applied?date={TODAY}", headers=self.auth())
        self.assertEqual(code, 200)
        self.assertEqual([j["company"] for j in listed["jobs"]], ["Acme"])
        code, default = request(self.port, "GET", "/api/manual-applied", headers=self.auth())
        self.assertEqual([j["company"] for j in default["jobs"]], ["Acme"])
        self.assertEqual(request(self.port, "GET", "/api/manual-applied?date=junk", headers=self.auth())[0], 400)

    def test_host_check_still_applies(self):
        code, _ = request(self.port, "POST", "/api/manual-applied", job(), self.auth(), host="evil.example.com")
        self.assertEqual(code, 403)
        self.assertEqual(request(self.port, "GET", "/api/manual-applied", headers=self.auth(), host="evil.example.com")[0], 403)
        self.nothing_written()
        code, _ = request(self.port, "POST", "/api/manual-applied", job(), self.auth(), host="my-mac.example-tailnet.ts.net")
        self.assertEqual(code, 200)  # the Tailscale host is allowed

    def test_other_post_routes_still_need_the_page_origin(self):
        code, out = request(self.port, "POST", "/api/override", {"url": "x", "note": "y"}, self.auth())
        self.assertEqual(code, 403, out)  # the token never replaces the Origin check anywhere else

    def test_bad_bodies(self):
        self.assertEqual(request(self.port, "POST", "/api/manual-applied", b"{not json", self.auth())[0], 400)
        self.assertEqual(request(self.port, "POST", "/api/manual-applied", b"", self.auth())[0], 400)
        self.assertEqual(request(self.port, "POST", "/api/manual-applied", b"[1, 2]", self.auth())[0], 400)
        code, out = request(self.port, "POST", "/api/manual-applied", job(company=""), self.auth())
        self.assertEqual(code, 400, out)
        self.assertEqual(request(self.port, "POST", "/api/manual-applied", headers=self.auth(),
                                 raw_length=manual_api.MAX_BODY_BYTES + 1)[0], 413)
        self.nothing_written()

    def test_a_pdf_of_a_few_megabytes_gets_through_the_size_limit(self):
        pdf = b"%PDF-1.5 " + b"0" * (3 * 1024 * 1024)  # bigger than the dashboard's 1 MB POST cap
        code, out = request(self.port, "POST", "/api/manual-applied",
                            job(resume_pdf_base64=base64.b64encode(pdf).decode()), self.auth())
        self.assertEqual(code, 200, out)
        self.assertEqual((self.root / out["folder"] / "Test_Resume.pdf").stat().st_size, len(pdf))

    def test_leads_matching_a_manual_application_are_hidden(self):
        self.post(job(source_url="https://www.linkedin.com/jobs/view/4498622403/"))
        leads = [{"id": "a", "status": "NEW", "url": "https://careers-acme.icims.com/jobs/22412/x/job"},
                 {"id": "b", "status": "NEW", "url": "https://www.linkedin.com/jobs/view/software-engineer-at-acme-4498622403"},
                 {"id": "c", "status": "NEW", "url": "https://unrelated.example.com/1", "job_link": "https://www.linkedin.com/jobs/view/4498622403"},
                 {"id": "d", "status": "NEW", "url": "https://unrelated.example.com/2"}]
        shown = self.server.visible_data({"jobs": [], "leads": leads})["leads"]
        self.assertEqual([l["id"] for l in shown], ["d"])


if __name__ == "__main__":
    unittest.main()
