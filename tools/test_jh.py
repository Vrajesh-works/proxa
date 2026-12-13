"""Tests for tools/jh.py. Run from the Proxa root: python -m unittest tools/test_jh.py

Every test builds a throwaway Proxa folder with synthetic data (no personal files are read).
"""
import csv
import io
import json
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jh  # noqa: E402

CONFIG = """# Config
- Resume PDF file name: Test_Resume.pdf
- Expected PDF Producer: MiKTeX pdfTeX
- Resume review before applying: Yes

## Resume structure
| # | Company | Bullets | Line pattern | Treatment |
|---|---|---|---|---|
| 1 | Acme Corp | 2 | 2,1 | primary |
| 2 | Beta Labs | 1 | 1 | other |

- Projects on resume: 1, with 1 bullets each (line pattern 1)

## Resume checks
- Banned resume words: so; 99.9%
- Job titles that may change: Beta Labs (must end with "Intern")
- Max uses of one opening word: 2
- Joined opening verbs: Not allowed
- Bold keywords per bullet: 1-3
- Min items per skills line: 2
- Version numbers in skills: Not allowed
- One backend language per job: Yes
- One-line bullet min fill: 0.80
"""

TEMPLATE = r"""\documentclass{article}
\begin{document}
\begin{center}
    \textbf{\Huge \scshape Test Person} \\
    \small 555-123-4567 $|$ \href{mailto:test@example.com}{\underline{test@example.com}} $|$ {Boston, MA}
\end{center}
\section{education}
    \resumeSubheading
      {Example University}{Boston, MA}
      {Master of Science}{Sep 2024 - Dec 2026}
\section{experience}
    \resumeSubheading
      {Software Engineer}{Jan 2026 - Sep 2026}
      {Acme Corp}{Boston, MA}
      \resumeItemListStart
        \resumeItem{} % 2-line bullet
        \resumeItem{}
      \resumeItemListEnd
    \resumeSubheading
      {Software Engineer Intern}{May 2022 - Aug 2022}
      {Beta Labs}{India}
      \resumeItemListStart
        \resumeItem{}
      \resumeItemListEnd
\section{projects}
      \resumeProjectHeading
          {\textbf{Project Title} $|$ \emph{}}{GitHub}
          \resumeItemListStart
            \resumeItem{}
          \resumeItemListEnd
\section{technical skills}
     \textbf{Languages} {:} {}\\
     \textbf{Frameworks} {:} {}
\end{document}
"""


def resume(acme_title="Software Engineer", beta_title="Backend Engineer Intern", acme_dates="Jan 2026 - Sep 2026",
           b1=r"Built a \textbf{Python} service that parses chemical structures into XML for patent filings",
           b2=r"Added \textbf{schema} checks that flag mismatched sequence data before submission",
           b3=r"Wrote \textbf{Python} billing services for a clinic management system",
           p1=r"Developed a \textbf{FastAPI} claims portal with an audit trail on every change",
           skills="Python, SQL", before_projects=""):
    return rf"""\documentclass{{article}}
\begin{{document}}
\begin{{center}}
    \textbf{{\Huge \scshape Test Person}} \\
    \small 555-123-4567 $|$ \href{{mailto:test@example.com}}{{\underline{{test@example.com}}}} $|$ {{Austin, TX}}
\end{{center}}
\section{{education}}
    \resumeSubheading
      {{Example University}}{{Boston, MA}}
      {{Master of Science}}{{Sep 2024 - Dec 2026}}
\section{{experience}}
    \resumeSubheading
      {{{acme_title}}}{{{acme_dates}}}
      {{Acme Corp}}{{Boston, MA}}
      \resumeItemListStart
        \resumeItem{{\begin{{justify}}{b1}\end{{justify}}}}
        \resumeItem{{\begin{{justify}}{b2}\end{{justify}}}}
      \resumeItemListEnd
    \resumeSubheading
      {{{beta_title}}}{{May 2022 - Aug 2022}}
      {{Beta Labs}}{{India}}
      \resumeItemListStart
        \resumeItem{{\begin{{justify}}{b3}\end{{justify}}}}
      \resumeItemListEnd
{before_projects}
\section{{projects}}
      \resumeProjectHeading
          {{\textbf{{ClaimDesk}} $|$ \emph{{Python, FastAPI}}}}{{GitHub}}
          \resumeItemListStart
            \resumeItem{{\begin{{justify}}{p1}\end{{justify}}}}
          \resumeItemListEnd
\section{{technical skills}}
     \textbf{{Languages}} {{:}} {{{skills}}}\\
     \textbf{{Frameworks}} {{:}} {{FastAPI, React}}
\end{{document}}
"""


# What MiKTeX's pdftotext -layout prints for the resume above: bullets at indent 2, continuations at 4.
LAYOUT_OK = """Software Engineer
  • Built a Python service that parses chemical structures into XML for patent filings and more words
    here on the second line
  • Added schema checks that flag mismatched sequence data before a submission goes out the door
Beta Labs
  • Wrote Python billing services for a clinic management system with role access and more text here
ClaimDesk
  • Developed a FastAPI claims portal with an audit trail on every change and optimistic locking too
"""
PDFINFO_OK = "Creator:  LaTeX with hyperref\nProducer:  MiKTeX pdfTeX-1.40.29\nAuthor:  \nPages:  1\n"


def fake_run(pdfinfo=PDFINFO_OK, layout=LAYOUT_OK):
    def run(cmd, cwd=None, timeout=120):
        name = Path(cmd[0]).name.lower()
        if "pdfinfo" in name:
            return 0, pdfinfo, ""
        if "pdftotext" in name:
            return 0, layout, ""
        return 0, "", ""  # pdflatex
    return run


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "profile").mkdir()
        (self.root / "applications").mkdir()
        (self.root / "profile" / "config.md").write_text(CONFIG, encoding="utf-8")
        (self.root / "profile" / "resume_template.tex").write_text(TEMPLATE, encoding="utf-8")
        self.p = jh.paths(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def jh(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = jh.main(["--root", str(self.root), *args])
        return code, out.getvalue()

    def tracker_rows(self):
        return list(csv.DictReader(io.StringIO((self.root / "tracker.csv").read_text(encoding="utf-8"))))

    def add_tracker(self, status, company="Acme", title="Engineer", url="https://jobs.example.com/1", when=None):
        jh.append_rows(self.p, [{"Run time": when or jh.stamp(), "Company": company, "Title": title, "URL": url,
                                 "Posted": "", "Match score": "", "Status": status, "Fit summary": "",
                                 "Edits made": "", "Resume PDF": "", "Notes": "Jobright: x"}])

    def job_folder(self, status="APPROVED", name="2026-01-01_Acme_Engineer", company="Acme", title="Engineer",
                   url="https://jobs.example.com/1", tex=None):
        folder = self.root / "applications" / name
        folder.mkdir()
        (folder / "review.md").write_text(f"Status: {status}\nCompany: {company}\nTitle: {title}\nURL: {url}\n"
                                          "Source: Jobright\nChange requests:\nQuestions:\n", encoding="utf-8")
        (folder / "resume.tex").write_text(tex or resume(), encoding="utf-8")
        time.sleep(0.01)
        (folder / "Test_Resume.pdf").write_bytes(b"%PDF-1.5 test")
        return folder


class LockTests(Base):
    def test_acquire_busy_stale_release(self):
        code, out = self.jh("lock", "acquire")
        self.assertEqual(code, 0, out)
        self.assertIn("OK run R", out)
        code, out = self.jh("lock", "acquire")
        self.assertEqual(code, 2)
        self.assertTrue(out.startswith("BUSY"))
        old = (datetime.now() - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M")
        self.p["lock"].write_text(f"{old} run=Rold", encoding="utf-8")
        code, out = self.jh("lock", "acquire")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.jh("lock", "release")[0], 0)
        self.assertFalse(self.p["lock"].exists())
        types = [e["type"] for e in jh.read_events(self.p)]
        self.assertEqual(types, ["run_start", "run_start", "run_end", "note"])  # note: run ended with no sweep logged

    def test_refresh_keeps_run_id(self):
        self.jh("lock", "acquire")
        run = jh.current_run(self.p)
        self.jh("lock", "refresh")
        self.assertEqual(jh.current_run(self.p), run)

    def test_refresh_refuses_another_runs_lock(self):
        self.jh("lock", "acquire")
        code, out = self.jh("lock", "refresh", "--run", "R-someone-else")
        self.assertEqual(code, 2, out)
        self.assertTrue(out.startswith("BUSY"), out)
        self.assertEqual(self.jh("lock", "refresh", "--run", jh.current_run(self.p))[0], 0)

    def test_wait_review_does_not_recreate_a_released_lock(self):
        import wait_review
        self.jh("lock", "acquire")
        run = wait_review.lock_run(self.p["lock"])
        self.assertTrue(wait_review.write_lock(self.p["lock"], run))
        self.assertFalse(wait_review.write_lock(self.p["lock"], " run=R-other"))
        self.jh("lock", "release")
        self.assertFalse(wait_review.write_lock(self.p["lock"], run))
        self.assertFalse(self.p["lock"].exists())


class MutexTests(unittest.TestCase):
    def test_second_holder_waits_then_gets_busy(self):
        path = Path(tempfile.mkdtemp()) / "x.mutex"
        with jh.mutex(path):
            with self.assertRaises(jh.Gate) as ctx:
                with jh.mutex(path, wait=0.3):
                    pass
            self.assertTrue(str(ctx.exception).startswith("BUSY"))
        with jh.mutex(path, wait=0.3):  # released on exit, so it can be taken again
            pass

    def test_released_when_the_body_raises(self):
        path = Path(tempfile.mkdtemp()) / "x.mutex"
        with self.assertRaises(ValueError):
            with jh.mutex(path):
                raise ValueError("boom")
        with jh.mutex(path, wait=0.3):
            pass


class ClaimTests(Base):
    def claim(self, company="Acme", title="Engineer", url="https://jobs.example.com/1"):
        return self.jh("claim", "--company", company, "--title", title, "--url", url, "--source", "Jobright")

    def test_claim_then_taken(self):
        code, out = self.claim()
        self.assertEqual(code, 0, out)
        folder = next(f for f in (self.root / "applications").iterdir() if f.is_dir())
        self.assertEqual(json.loads((folder / "claim.json").read_text())["company"], "Acme")
        code, out = self.claim(url="https://other.example.com/2")  # same company and title
        self.assertEqual(code, 2)
        self.assertTrue(out.startswith("TAKEN"))
        code, out = self.claim(company="Other", title="Thing")  # same URL
        self.assertEqual(code, 2)

    def test_tracker_blocks_recent_but_not_old_or_legacy_rows(self):
        self.add_tracker("SKIPPED")
        self.assertEqual(self.claim()[0], 2)
        (self.root / "tracker.csv").unlink()
        old = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d %H:%M")
        self.add_tracker("SKIPPED", when=old)
        self.add_tracker("REFERRAL")
        self.assertEqual(self.claim()[0], 0)

    def test_legacy_folder_name_blocks(self):
        # Dated today: folders older than SAME_JOB_DAYS are ignored, so a fixed date would rot.
        folder = f"{datetime.now():%Y-%m-%d}_Acme_Engineer"
        (self.root / "applications" / folder).mkdir()
        code, out = self.claim(url="https://new.example.com/9")
        self.assertEqual(code, 2, out)
        self.assertIn(folder, out)


class LogTests(Base):
    def log(self, rows):
        path = self.root / "rows.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        return self.jh("log", "--file", str(path))

    def test_applied_needs_confirmation_and_pdf(self):
        folder = self.job_folder()
        row = {"company": "Acme", "title": "Engineer", "url": "https://jobs.example.com/1", "status": "APPLIED",
               "source": "Jobright", "folder": str(folder)}
        code, out = self.log(row)
        self.assertEqual(code, 2)
        self.assertIn("confirmation", out)
        self.assertFalse((self.root / "tracker.csv").exists())
        (folder / "applying.lock").write_text("x")
        row["confirmation"] = "Thank you for applying to Acme"
        code, out = self.log(row)
        self.assertEqual(code, 0, out)
        rows = self.tracker_rows()
        self.assertEqual(rows[0]["Status"], "APPLIED")
        self.assertTrue(rows[0]["Resume PDF"].endswith("Test_Resume.pdf"))
        self.assertTrue(rows[0]["Notes"].startswith("Jobright:"))
        self.assertIn("Status: APPLIED", (folder / "review.md").read_text())
        self.assertFalse((folder / "applying.lock").exists())

    def test_crlf_and_quoting_kept(self):
        (self.root / "tracker.csv").write_bytes(('"' + '","'.join(jh.TRACKER_COLUMNS) + '"\r\n').encode())
        code, out = self.log({"company": 'Q "Co", Inc', "title": "Dev\nOne", "url": "u1", "status": "SKIPPED",
                              "source": "LinkedIn", "notes": "Posted 3 days ago — too old"})
        self.assertEqual(code, 0, out)
        raw = (self.root / "tracker.csv").read_bytes()
        self.assertEqual(raw.count(b"\r\n"), 2)
        row = self.tracker_rows()[0]
        self.assertEqual(row["Company"], 'Q "Co", Inc')
        self.assertEqual(row["Title"], "Dev One")
        self.assertEqual(row["Notes"], "LinkedIn: Posted 3 days ago - too old")
        self.assertRegex(row["Run time"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")

    def test_finish_yourself_notes(self):
        code, out = self.log({"company": "A", "title": "B", "url": "u", "status": "LIKED-MANUAL", "source": "Jobright",
                              "notes": "needs manual"})
        self.assertEqual(code, 2)
        code, out = self.log({"company": "A", "title": "B", "url": "u", "status": "LIKED-MANUAL", "source": "Jobright",
                              "why": "required question 'Are you a US citizen?' has no decline option",
                              "stopped_at": "Workday step 3 of 6", "you_do": "answer it and submit"})
        self.assertEqual(code, 0, out)
        notes = self.tracker_rows()[0]["Notes"]
        self.assertTrue(jh.FINISH_RE.match(notes), notes)
        self.assertIn("Found on Jobright.", notes)

    def test_source_required_and_skip_dedupe(self):
        row = {"company": "A", "title": "B", "url": "u", "status": "SKIPPED", "notes": "old"}
        self.assertEqual(self.log(row)[0], 2)
        row["source"] = "Indeed"
        self.assertEqual(self.log(row)[0], 0)
        code, out = self.log(row)
        self.assertEqual(code, 0)
        self.assertIn("not logged again", out)
        self.assertEqual(len(self.tracker_rows()), 1)

    def test_batch_writes_good_rows_refuses_bad(self):
        code, out = self.log([{"company": "A", "title": "B", "url": "u1", "status": "SKIPPED", "source": "Indeed"},
                              {"company": "C", "title": "D", "url": "u2", "status": "MAYBE", "source": "Indeed"}])
        self.assertEqual(code, 2)
        self.assertIn("refused 1", out)
        self.assertEqual([r["Company"] for r in self.tracker_rows()], ["A"])

    def test_questions_changes_review_only(self):
        folder = self.job_folder()
        code, out = self.log({"company": "Acme", "title": "Engineer", "url": "u", "status": "QUESTIONS",
                              "folder": str(folder)})
        self.assertEqual(code, 0, out)
        self.assertFalse((self.root / "tracker.csv").exists())
        self.assertIn("Status: QUESTIONS", (folder / "review.md").read_text())

    def test_duplicate_applied_is_flagged(self):
        self.add_tracker("APPLIED", when=(datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M"))
        folder = self.job_folder(name="2026-01-02_Acme_Engineer")
        code, out = self.log({"company": "Acme", "title": "Engineer", "url": "https://jobs.example.com/1",
                              "status": "APPLIED", "source": "Jobright", "folder": str(folder),
                              "confirmation": "Application received"})
        self.assertEqual(code, 0, out)
        self.assertIn("POSSIBLE DUPLICATE", self.tracker_rows()[-1]["Notes"])

    def test_repeated_applied_call_writes_once(self):
        folder = self.job_folder()
        row = {"company": "Acme", "title": "Engineer", "url": "https://jobs.example.com/1", "status": "APPLIED",
               "source": "Jobright", "folder": str(folder), "confirmation": "Application received"}
        self.assertEqual(self.log(row)[0], 0)
        code, out = self.log(row)
        self.assertEqual(code, 0)
        self.assertIn("not logged again", out)
        self.assertEqual(len(self.tracker_rows()), 1)


class StartApplyTests(Base):
    def test_needs_approved(self):
        folder = self.job_folder(status="PENDING")
        with mock.patch.object(jh, "run", fake_run()):
            code, out = self.jh("start-apply", str(folder))
        self.assertEqual(code, 2)
        self.assertIn("APPROVED", out)

    def test_approved_then_second_agent_refused(self):
        folder = self.job_folder()
        with mock.patch.object(jh, "run", fake_run()):
            code, out = self.jh("start-apply", str(folder))
            self.assertEqual(code, 0, out)
            code, out = self.jh("start-apply", str(folder))
        self.assertEqual(code, 2)
        self.assertIn("another agent", out)

    def test_already_applied_refused(self):
        self.add_tracker("APPLIED")
        folder = self.job_folder()
        with mock.patch.object(jh, "run", fake_run()):
            code, out = self.jh("start-apply", str(folder))
        self.assertEqual(code, 2)
        self.assertIn("already applied", out)

    def test_hard_rule_blocks_but_style_does_not(self):
        folder = self.job_folder(tex=resume(b2=r"Added \textbf{schema} checks so data matches before submission"))
        with mock.patch.object(jh, "run", fake_run()):
            self.assertEqual(self.jh("start-apply", str(folder))[0], 0)  # 'so' is a style rule
        folder2 = self.job_folder(name="2026-01-01_Acme_Engineer2", title="Engineer 2", url="u2",
                                  tex=resume(acme_dates="Jan 2025 - Sep 2026"))
        with mock.patch.object(jh, "run", fake_run()):
            code, out = self.jh("start-apply", str(folder2))
        self.assertEqual(code, 2)
        self.assertIn("dates", out)


class ResumeCheckTests(Base):
    def problems(self, tex=None, **kw):
        folder = self.job_folder(tex=tex)
        with mock.patch.object(jh, "run", fake_run(**kw)):
            return [m for _, m in jh.check_resume(self.p, folder, build=False)[0]]

    def test_clean_resume_passes(self):
        self.assertEqual(self.problems(), [])

    def test_fixed_facts(self):
        out = self.problems(resume(acme_title="AI Software Engineer", beta_title="Backend Engineer"))
        self.assertTrue(any("must stay 'Software Engineer'" in m for m in out), out)
        self.assertTrue(any("must end with 'Intern'" in m for m in out), out)

    def test_writing_rules(self):
        out = self.problems(resume(b1=r"Utilized \textbf{Python} and built a pipeline -- fast, at 99.9\% uptime",
                                   b2=r"Designed and built \textbf{schema} checks so data matches"))
        joined = " | ".join(out)
        self.assertIn("banned word: utilized", joined)
        self.assertIn("dash", joined)
        self.assertIn("'99.9%'", joined)
        self.assertIn("'so'", joined)
        self.assertIn("two verbs", joined)

    def test_cpu_utilization_is_fine(self):
        self.assertEqual(self.problems(resume(b2=r"Added \textbf{schema} checks that cut CPU utilization in half")), [])

    def test_pdf_metadata_and_pages(self):
        out = self.problems(pdfinfo="Producer: pdfTeX-1.40\nAuthor: Someone\nPages: 2\nCreator: Claude\n")
        joined = " | ".join(out)
        for piece in ("2 pages", "Producer", "Author", "Creator"):
            self.assertIn(piece, joined)

    def test_line_pattern(self):
        joined = " | ".join(self.problems(layout=LAYOUT_OK.replace("\n    here on the second line", "")))
        self.assertIn("Acme Corp bullet 1 takes 1 lines", joined)

    def test_one_line_fill(self):
        joined = " | ".join(self.problems(layout=LAYOUT_OK.replace("before a submission goes out the door", "short")))
        self.assertIn("Acme Corp bullet 2 fills", joined)

    def test_mixed_backend_and_skills(self):
        out = self.problems(resume(b2=r"Added \textbf{Java} checks that flag mismatched sequence data", skills="Python"))
        joined = " | ".join(out)
        self.assertIn("mixes backend languages: Java, Python", joined)
        self.assertIn("'Languages' lists 1 items", joined)

    def test_comment_saying_how_it_was_made(self):
        out = self.problems(resume(before_projects="% generated by Claude"))
        self.assertTrue(any("how it was made" in m for m in out), out)

    def test_bullets_naming_ai_tools_are_fine(self):
        self.assertEqual(self.problems(resume(p1=r"Developed a \textbf{FastAPI} agent with Claude and OpenAI adapters")), [])


class StructureTests(unittest.TestCase):
    def test_table_with_and_without_line_patterns(self):
        rows, projects = jh.resume_structure(CONFIG)
        self.assertEqual(rows, [("Acme Corp", 2, [2, 1]), ("Beta Labs", 1, [1])])
        self.assertEqual(projects, (1, 1, [1]))
        example = "| # | Company | Bullets | Treatment |\n|---|---|---|---|\n| 1 | Company A | 7 | primary: most recent |\n\n" \
                  "- Projects on resume: 2, with 3 bullets each\n"
        rows, projects = jh.resume_structure(example)
        self.assertEqual(rows, [("Company A", 7, None)])
        self.assertEqual(projects, (2, 3, None))


class PdfBulletTests(unittest.TestCase):
    def test_both_indent_styles(self):
        a = "• one\n  two\n\n• three\nHeading\n"
        b = "  • one\n    two\n  • three\n                     Boston, MA\n"
        for text in (a, b):
            self.assertEqual([len(x) for x in jh.pdf_bullets(text)], [2, 1])


class AuditTests(Base):
    def test_finds_bad_rows(self):
        self.add_tracker("APPLIED", when="2026-01-01")
        self.add_tracker("APPLIED")
        self.add_tracker("LIKED-MANUAL", title="Other")
        issues = jh.audit(self.p)["issues"]
        self.assertEqual(len(issues["bad_run_time"]), 1)
        self.assertEqual(len(issues["duplicates"]), 1)
        self.assertEqual(len(issues["finish_notes"]), 1)
        self.assertEqual(len(issues["applied_no_pdf"]), 2)
        with open(self.root / "tracker.csv", "a", encoding="utf-8") as f:
            f.write('"2026-01-02 10:00","X","Y","u","","","APPLIED","","","applications/a","/b.pdf","notes"\n')
        self.assertEqual(len(jh.audit(self.p)["issues"]["extra_columns"]), 1)


class EgMAuditRegressionTests(Base):
    def check(self, bullet):
        tex = resume(p1=bullet)
        with mock.patch.object(jh, "run", fake_run()):
            return [m for _, m in jh.check_resume(self.p, self.job_folder(tex=tex), build=False)[0]]

    def test_banned_word_inside_href_url_is_not_flagged(self):
        self.assertEqual(self.check(r"Built \href{https://example.com/spearheaded}{\textbf{FastAPI}} service"), [])

    def test_visible_banned_word_in_href_text_is_flagged(self):
        probs = self.check(r"Built \href{https://example.com/x}{\textbf{spearheaded}} service")
        self.assertTrue(any("spearheaded" in m for m in probs), probs)

    def test_bad_args_exit_1(self):
        with mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(jh.main(["--root", str(self.root), "log"]), 1)

    def test_running_change_blocks_start_apply(self):
        folder = self.job_folder()
        (self.root / "os").mkdir(exist_ok=True)
        (self.root / "os" / "changes.json").write_text(json.dumps({folder.name: {"state": "running"}}), encoding="utf-8")
        with mock.patch.object(jh, "run", fake_run()):
            code, out = self.jh("start-apply", str(folder))
        self.assertEqual(code, 2)
        self.assertIn("resume change is currently running", out)

    def test_old_folder_ignored_after_days(self):
        self.job_folder(name="2020-01-01_Acme_Engineer", company="Acme", title="Engineer", url="https://old")
        self.assertEqual(jh.find_same_job(self.p, "Acme", "Engineer", ["https://new"], days=60), [])


class ManualMatchTests(Base):
    """Jobs applied by hand elsewhere (application-manual/, Proxa Manual API): Proxa must never apply to them again."""

    def manual_folder(self, name=None, company="Acme", title="Engineer", apply_url="https://jobs.example.com/m1",
                      aliases=(), job_ids=(), source_url="", status="APPLIED"):
        name = name or f"{datetime.now():%Y-%m-%d}_{jh.slug_company(company)}_{jh.slug_title(title)}"  # today: inside the 60 day window
        folder = self.root / "application-manual" / name
        folder.mkdir(parents=True)
        (folder / "review.md").write_text(f"Status: {status}\nCompany: {company}\nTitle: {title}\nURL: {apply_url}\n"
                                          "Source: Manual (Windows)\n", encoding="utf-8")
        (folder / "manual.json").write_text(json.dumps({"company": company, "title": title, "apply_url": apply_url,
                                                        "source_url": source_url, "company_aliases": list(aliases),
                                                        "job_ids": list(job_ids)}), encoding="utf-8")
        return folder

    def same(self, company, title, urls=("https://new.example.com/x",), **kw):
        return jh.find_same_job(self.p, company, title, list(urls), **kw)

    def test_different_job_ids_from_the_same_system_are_different_jobs(self):
        old = "https://careers-cotiviti.icims.com/jobs/20757/associate-software-engineer/job"
        jh.append_rows(self.p, [{"Run time": jh.stamp(), "Company": "Cotiviti", "Title": "Associate Software Engineer (remote USA)",
                                 "URL": old, "Posted": "", "Match score": "", "Status": "APPLIED", "Fit summary": "",
                                 "Edits made": "", "Resume PDF": "", "Notes": ""}])
        self.manual_folder(company="Cotiviti", title="Associate Software Engineer", apply_url=old, job_ids=["icims:20757"])
        new = "https://careers-cotiviti.icims.com/jobs/22412/associate-software-engineer/job"
        kw = dict(job_ids=["icims:22412", "li:4498622403"], statuses={"APPLIED"})
        self.assertEqual(self.same("Cotiviti", "Associate Software Engineer", urls=(new,), **kw), [])
        # same system, same id: a duplicate even with another title
        self.assertTrue(self.same("Cotiviti", "Something Else", urls=(new.replace("22412", "20757"),), statuses={"APPLIED"}))
        # the new job has no id: company and title still match
        self.assertTrue(self.same("Cotiviti", "Associate Software Engineer", urls=("https://x.example.com/1",), statuses={"APPLIED"}))
        # an id from a system the old job has no id in does not separate them
        self.assertTrue(self.same("Cotiviti", "Associate Software Engineer", urls=("https://x.example.com/1",),
                                  job_ids=["li:4498622403"], statuses={"APPLIED"}))

    def test_different_job_ids_helper(self):
        self.assertTrue(jh.different_job_ids({"icims:1", "li:5"}, {"icims:2"}))
        self.assertTrue(jh.different_job_ids({"icims:1", "li:5"}, {"icims:2", "li:5"}))  # one system differing is enough
        self.assertFalse(jh.different_job_ids({"icims:1", "li:5"}, {"icims:1", "gh:9"}))
        self.assertFalse(jh.different_job_ids({"icims:1"}, {"li:2"}))
        self.assertTrue(jh.different_job_ids({"indeed:aaaaaaaa"}, {"indeed:bbbbbbbb"}))
        self.assertTrue(jh.different_job_ids({"jobright:aaaaaaaa"}, {"jobright:bbbbbbbb"}))
        self.assertTrue(jh.different_job_ids({"sr:111111"}, {"sr:222222"}))
        self.assertFalse(jh.different_job_ids({"sr:111111"}, {"indeed:bbbbbbbb"}))
        self.assertFalse(jh.different_job_ids(set(), {"icims:2"}))

    def test_title_key_drops_brackets_and_locations(self):
        base = jh.title_key("Associate Software Engineer")
        for variant in ("Associate Software Engineer (remote USA)", "Associate Software Engineer - Remote",
                        "Associate Software Engineer Remote in USA", "Associate Software Engineer, Boston, MA",
                        "Associate Software Engineer - Boston, MA", "Associate Software Engineer [Hybrid]",
                        "Associate Software Engineer | Remote (US)", "Associate Software Engineer, Remote"):
            self.assertEqual(jh.title_key(variant), base, variant)

    def test_title_key_keeps_real_differences(self):
        base = jh.title_key("Software Engineer")
        for other in ("Software Engineer I", "Software Engineer II", "Backend Software Engineer", "Software Engineer, Backend, AI"):
            self.assertNotEqual(jh.title_key(other), base, other)
        self.assertTrue(jh.title_key("(Contract)"))  # never an empty key

    def test_job_ids_from_url(self):
        cases = {
            "https://www.linkedin.com/jobs/view/4498622403/?trk=x": "li:4498622403",
            "https://www.linkedin.com/jobs/view/software-engineer-at-acme-4498622403": "li:4498622403",
            "https://www.linkedin.com/jobs/search/?currentJobId=4498622403&keywords=x": "li:4498622403",
            "https://careers-acme.icims.com/jobs/22412/software-engineer/job": "icims:22412",
            "https://job-boards.greenhouse.io/acme/jobs/5280545007": "gh:5280545007",
            "https://acme.com/careers?gh_jid=5280545007": "gh:5280545007",
            "https://jobs.lever.co/acme/e500bcf3-19d8-4d3c-b340-4d76e4a55b40/apply": "lever:e500bcf3-19d8-4d3c-b340-4d76e4a55b40",
            "https://jobs.ashbyhq.com/acme/e500bcf3-19d8-4d3c-b340-4d76e4a55b40": "ashby:e500bcf3-19d8-4d3c-b340-4d76e4a55b40",
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Remote/Software-Engineer_R-12345": "wd:r-12345",
            "https://www.indeed.com/viewjob?jk=03ecbb11f46ebca9&from=x": "indeed:03ecbb11f46ebca9",
            "https://jobright.ai/jobs/info/6a1b2c3d4e5f6a7b8c9d0e1f": "jobright:6a1b2c3d4e5f6a7b8c9d0e1f",
        }
        for url, want in cases.items():
            self.assertIn(want, jh.job_ids_from_url(url), url)
        self.assertEqual(jh.job_ids_from_url("https://example.com/careers"), set())

    def test_alias_file_groups_names(self):
        (self.root / "profile" / "company_aliases.txt").write_text("# comment\nstructure health = cotiviti\n", encoding="utf-8")
        self.assertEqual(jh.company_variants(self.p, "Cotiviti"), {"cotiviti", "structurehealth"})
        self.assertEqual(jh.company_variants(self.p, "Acme", ["Acme Inc Holdings"]), {"acme", "acmeholdings"})

    def test_manual_folder_is_scanned(self):
        folder = self.manual_folder()
        hits = self.same("Acme", "Engineer")
        self.assertTrue(hits and hits[0].startswith("application-manual/" + folder.name), hits)
        self.assertEqual(self.same("Other", "Thing"), [])

    def test_manual_match_on_title_with_location_suffix(self):
        self.manual_folder(title="Associate Software Engineer")
        self.assertTrue(self.same("Acme", "Associate Software Engineer (remote USA)"))
        self.assertTrue(self.same("Acme", "Associate Software Engineer, Boston, MA"))

    def test_manual_match_on_aliases_in_manual_json_and_alias_file(self):
        self.manual_folder(company="Structure Health", title="Data Platform Engineer", aliases=["Cotiviti"])
        self.assertTrue(self.same("Cotiviti", "Data Platform Engineer"))
        self.manual_folder(name="2026-12-07_Initech_Engineer", company="Initech", title="QA Engineer")
        self.assertEqual(self.same("Initrode", "QA Engineer"), [])
        (self.root / "profile" / "company_aliases.txt").write_text("initech = initrode\n", encoding="utf-8")
        self.assertTrue(self.same("Initrode", "QA Engineer"))

    def test_manual_match_on_job_id_and_url(self):
        self.manual_folder(company="Zed", title="Role One", apply_url="https://zed.example.com/apply/1",
                           source_url="https://www.linkedin.com/jobs/view/4498622403/", job_ids=["icims:22412"])
        # same LinkedIn job under another URL shape, different company and title text
        self.assertTrue(self.same("Zed Corp Global", "Another Title", ["https://www.linkedin.com/jobs/search/?currentJobId=4498622403"]))
        # the job id given by the caller
        self.assertTrue(self.same("Nobody", "Nothing", ["https://x.example.com"], job_ids=["icims:22412"]))
        # the exact apply URL
        self.assertTrue(self.same("Nobody", "Nothing", ["https://zed.example.com/apply/1/"]))
        self.assertEqual(self.same("Nobody", "Nothing", ["https://x.example.com"], job_ids=["icims:99999"]), [])

    def test_tracker_row_matches_by_id_and_alias(self):
        self.add_tracker("APPLIED", company="Acme", title="Engineer", url="https://careers-acme.icims.com/jobs/22412/engineer/job")
        self.assertTrue(self.same("Other Name", "Different", ["https://other.example.com/?x=1"], job_ids=["icims:22412"]))
        self.assertTrue(self.same("Acme Careers", "Engineer", aliases=["Acme"]))

    def test_statuses_filter_applies_to_manual_folders(self):
        self.manual_folder(status="CLOSED")
        self.assertEqual(self.same("Acme", "Engineer", statuses={"APPLIED"}), [])
        self.assertTrue(self.same("Acme", "Engineer"))

    def test_claim_is_taken_by_a_manual_application(self):
        self.manual_folder(title="Associate Software Engineer")
        code, out = self.jh("claim", "--company", "Acme", "--title", "Associate Software Engineer (remote USA)",
                            "--url", "https://new.example.com/9", "--source", "Jobright")
        self.assertEqual(code, 2, out)
        self.assertTrue(out.startswith("TAKEN"), out)
        self.assertIn("application-manual/", out)

    def test_start_apply_refuses_a_job_applied_by_hand(self):
        folder = self.job_folder(status="APPROVED", company="Acme", title="Engineer", url="https://jobs.example.com/1")
        self.manual_folder(company="Acme", title="Engineer (remote)", apply_url="https://elsewhere.example.com/q")
        with mock.patch.object(jh, "run", fake_run()):
            code, out = self.jh("start-apply", str(folder))
        self.assertEqual(code, 2, out)
        self.assertTrue(out.startswith("REFUSED already applied"), out)
        self.assertIn("application-manual/", out)

    def log_manual(self, folder, **extra):
        req = {"company": "Acme", "title": "Engineer", "url": "https://jobs.example.com/m1", "status": "APPLIED",
               "source": "Manual (Windows)", "notes": "applied by hand at 2026-12-07T09:30:00.",
               "confirmation": "Applied by hand and reported from the Windows laptop",
               "folder": f"application-manual/{folder.name}", **extra}
        path = self.root / "req.json"
        path.write_text(json.dumps(req), encoding="utf-8")
        return self.jh("log", "--file", str(path))

    def test_log_accepts_a_manual_folder_without_a_pdf(self):
        folder = self.manual_folder()
        code, out = self.log_manual(folder)
        self.assertEqual(code, 0, out)
        row = self.tracker_rows()[0]
        self.assertEqual((row["Status"], row["Resume PDF"]), ("APPLIED", ""))
        self.assertTrue(row["Notes"].startswith("Manual (Windows): "), row["Notes"])
        self.assertEqual(jh.review_fields(folder)["Status"], "APPLIED")
        self.assertEqual(jh.audit(self.p)["issues"]["applied_no_pdf"], [])

    def test_log_uses_the_manual_folders_pdf_when_there_is_one(self):
        folder = self.manual_folder()
        (folder / "Test_Resume.pdf").write_bytes(b"%PDF-1.5 test")
        code, out = self.log_manual(folder)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tracker_rows()[0]["Resume PDF"], f"application-manual/{folder.name}/Test_Resume.pdf")

    def test_log_still_needs_a_pdf_for_a_normal_folder(self):
        folder = self.root / "applications" / "2026-12-07_Acme_Engineer"
        folder.mkdir()
        (folder / "review.md").write_text("Status: APPROVED\nCompany: Acme\nTitle: Engineer\n", encoding="utf-8")
        path = self.root / "req.json"
        path.write_text(json.dumps({"company": "Acme", "title": "Engineer", "url": "https://jobs.example.com/z", "status": "APPLIED",
                                    "source": "Jobright", "confirmation": "Application received, thank you",
                                    "folder": f"applications/{folder.name}"}), encoding="utf-8")
        code, out = self.jh("log", "--file", str(path))
        self.assertEqual(code, 2, out)
        self.assertIn("needs the uploaded resume PDF", out)


if __name__ == "__main__":
    unittest.main()
