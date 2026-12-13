"""Tests for POST/GET /api/manual-outreach (os/manual_outreach.py). Run: cd os && python3 -m unittest test_manual_outreach
Each test uses a throwaway folder; no personal file is touched and nothing is sent."""
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manual_outreach as mo  # noqa: E402
import manual_api  # noqa: E402

TODAY = datetime.now().strftime("%Y-%m-%d")


class FakeState:
    def __init__(self):
        self.d = {}

    def get(self, lid):
        return self.d.get(lid, {})

    def update(self, lid, **f):
        self.d[lid] = {**self.d.get(lid, {}), **f}


def item(**kw):
    body = {"company": "Acme", "job_title": "Associate Software Engineer", "apply_url": "https://jobs.acme.com/1",
            "job_ids": ["ashby:abc"], "contact_name": "Jane Doe", "contact_title": "Engineering Manager",
            "linkedin_url": "https://www.linkedin.com/in/janedoe/", "message": "Hi Jane, I applied for the role.",
            "status": "DRAFTED"}
    body.update(kw)
    return body


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = FakeState()

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, p):
        return mo.handle_post(self.root, p, self.state)

    def rows(self):
        path = self.root / "outreach" / "linkedin_notes.csv"
        return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))) if path.exists() else []

    def test_new_row_mapping(self):
        code, out = self.post(item(notes="warm intro"))
        self.assertEqual((code, out["ok"], out["duplicate"]), (200, True, False))
        self.assertEqual(out["logged"], "linkedin_notes.csv row written")
        r = self.rows()[0]
        self.assertEqual((r["Company"], r["Role"], r["Job URL"], r["Name"], r["Title"], r["Profile URL"]),
                         ("Acme", "Associate Software Engineer", "https://jobs.acme.com/1", "Jane Doe", "Engineering Manager",
                          "https://www.linkedin.com/in/janedoe/"))
        self.assertTrue(r["Notes"].startswith("Manual (Windows)"))
        self.assertIn("ashby:abc", r["Notes"])
        self.assertEqual(len(self.rows()[0]), 11)
        self.assertEqual(len(self.log()), 1)

    def log(self):
        return mo.list_day(self.root)

    def test_duplicate_by_url(self):
        self.post(item())
        code, out = self.post(item(contact_name="Someone Else", company="Other", linkedin_url="http://linkedin.com/in/JaneDoe?x=1"))
        self.assertEqual((code, out["duplicate"], out["match"]), (200, True, "linkedin_url"))
        self.assertEqual(len(self.rows()), 1)

    def test_duplicate_by_name_and_company(self):
        self.post(item(linkedin_url=""))
        code, out = self.post(item(contact_name="  jane DOE ", company="ACME", linkedin_url=""))
        self.assertEqual((code, out["duplicate"], out["match"]), (200, True, "contact_name+company"))
        self.assertEqual(len(self.rows()), 1)

    def test_message_over_300(self):
        code, out = self.post(item(message="x" * 301))
        self.assertEqual(code, 400)
        self.assertFalse(out["ok"])
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.post(item(message="x" * 300))[0], 200)

    def test_drafted_then_sent_updates(self):
        self.post(item())
        code, out = self.post(item(status="SENT", sent_at="2026-12-09T10:15:00"))
        self.assertEqual((code, out["duplicate"], out.get("updated")), (200, False, True))
        self.assertEqual(len(self.rows()), 1)
        r = self.rows()[0]
        st = self.state.get(mo.note_key(r["Profile URL"], r["Job URL"]))
        self.assertEqual((st["status"], st["msg_sent"]), ("SENT", "2026-12-09 10:15"))
        # sending SENT again is a plain duplicate
        self.assertTrue(self.post(item(status="SENT"))[1]["duplicate"])
        # a later DRAFTED never downgrades
        self.assertTrue(self.post(item(status="DRAFTED"))[1]["duplicate"])

    def test_sent_first_sets_state(self):
        self.post(item(status="SENT", sent_at="2026-12-09T10:15:00"))
        r = self.rows()[0]
        self.assertEqual(self.state.get(mo.note_key(r["Profile URL"], r["Job URL"]))["status"], "SENT")

    def test_validation_and_dashes(self):
        for bad in (item(status="DONE"), item(company=""), item(contact_name=""), item(message=""), item(linkedin_url="nope"),
                    item(status="SENT", sent_at="yesterday"), ["x"]):
            self.assertEqual(self.post(bad)[0], 400, bad)
        self.post(item(message="Hi \u2014 there \u2013 you", contact_title="VP \u2013 Eng"))
        r = self.rows()[0]
        self.assertNotIn("\u2014", r["Message"] + r["Title"])
        self.assertNotIn("\u2013", r["Message"] + r["Title"])

    def test_batch_and_idempotent(self):
        batch = {"items": [item(), item(contact_name="Bob", linkedin_url="https://www.linkedin.com/in/bob")]}
        code, out = self.post(batch)
        self.assertEqual((code, [r["duplicate"] for r in out["results"]]), (200, [False, False]))
        code, out = self.post(batch)
        self.assertEqual([r["duplicate"] for r in out["results"]], [True, True])
        self.assertEqual(len(self.rows()), 2)

    def test_existing_file_kept_append_only(self):
        path = self.root / "outreach" / "linkedin_notes.csv"
        path.parent.mkdir()
        old = '"Saved","Company","Role","Job URL","Name","Title","Profile URL","Relation","Degree","Message","Notes"\n"2026-11-30 10:17","Z","R","u","N","T","p","","","m",""'
        path.write_text(old, encoding="utf-8")  # no trailing newline
        self.post(item())
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(old + "\n"))
        self.assertEqual(len(self.rows()), 2)

    def test_bad_token(self):
        manual_api.ensure_token(self.root)
        tok = (self.root / "profile" / "manual_api_token.txt").read_text().strip()
        self.assertFalse(manual_api.token_ok(self.root, "wrong"))
        self.assertFalse(manual_api.token_ok(self.root, ""))
        self.assertTrue(manual_api.token_ok(self.root, tok))


if __name__ == "__main__":
    unittest.main()
