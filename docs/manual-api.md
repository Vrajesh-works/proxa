# Proxa Manual API

For jobs you applied to by hand on another computer (for example the Windows laptop running Aside in resume only mode).
Tell this Proxa about each job and it will never apply to it again, and the dashboard shows it.

The route lives in os/server.py (logic in os/manual_api.py). It answers only on this Mac (127.0.0.1) and on the Tailscale name of this Mac, like the rest of the dashboard. Funnel is never used.

## Address and token

- Address: `https://<this Mac>.<your tailnet>.ts.net:8443/api/manual-applied` (the same address as the dashboard, run `tailscale serve status`).
- Token: the text inside `profile/manual_api_token.txt` on this Mac. The dashboard creates the file when it starts (`secrets.token_urlsafe(32)`). Copy it to the laptop once, by hand, and keep it private. It is gitignored and is never printed or logged.
- Send it in the header `X-Proxa-Token`. A wrong or missing token gets 401.
- To change the token, delete the file and restart the dashboard.

## POST /api/manual-applied

One job object, or `{"jobs": [ ... ]}` for a batch (up to 100). Body up to about 12 MB, resume PDF up to 5 MB.

| Field | Notes |
|---|---|
| company, title, apply_url, applied_at, status | required. status is APPLIED, LIKED-MANUAL or SKIPPED. applied_at is ISO, for example `2026-12-07T09:30:00` (an offset or Z is converted to this Mac's time). |
| company_aliases | other names of the company, for example `["Cotiviti"]` |
| source_url | the page you found the job on, for example the LinkedIn job link |
| job_ids | `["icims:22412", "li:4498622403"]`. Ids are also read from the links (LinkedIn, iCIMS, Greenhouse, Lever, Ashby, Workday, Indeed, Jobright, SmartRecruiters). |
| source | default `Manual (Windows)` |
| location, posted, score, fit, edits, notes, confirmation | optional text for the tracker row |
| why, stopped_at, you_do | optional, only for LIKED-MANUAL |
| folder | your own folder name, kept as information only |
| resume_pdf_base64 | optional, the resume PDF as base64 |
| files | optional, `{"resume.tex": "...", "jd.txt": "..."}` saved next to the job |

What happens for each job:

1. It is compared with everything Proxa knows (tracker.csv, applications/, application-manual/) by company and aliases, title (brackets and location suffixes are ignored), links and job ids. If the job is already APPLIED the answer is `{"ok": true, "duplicate": true, "match": "..."}` and nothing is written. Repeating a call is safe.
2. `application-manual/<date>_<Company>_<Role>/` gets review.md (Status APPLIED), manual.json, the PDF (named by "Resume PDF file name" in profile/config.md) and your files.
3. The tracker row is written only by `python tools/jh.py log`. If jh.py refuses, you get 409 with its text and nothing stays behind.
4. One line is added to `manual_applied.jsonl`, and a run note is added to the dashboard.
5. The answer is `{"ok": true, "duplicate": false, "folder": "application-manual/<folder>"}`.

A bad body gets 400 with a clear message, a too large body 413. In a batch, one bad job rejects the whole batch with 400 before anything is written. A refusal inside a batch gives 409 and a `results` list with one answer per job.

## GET /api/manual-applied?date=YYYY-MM-DD

Same token. Returns `{"jobs": [...]}` for that day (default today) from manual_applied.jsonl, each with a `time` (HH:MM, this Mac's time).

## Example

```bash
curl -sS -X POST "https://my-mac.tailXXXX.ts.net:8443/api/manual-applied" \
  -H "X-Proxa-Token: $(cat manual_api_token.txt)" -H "Content-Type: application/json" \
  -d '{"company":"Acme","title":"Software Engineer","apply_url":"https://careers-acme.icims.com/jobs/22412/software-engineer/job",
       "applied_at":"2026-12-07T09:30:00","status":"APPLIED","job_ids":["icims:22412"],"company_aliases":["Acme Inc"]}'
```

## What it changes in Proxa

- `tools/jh.py` (used by `claim` and `start-apply`) also scans `application-manual/`, so a routine passes over, or refuses, any job you applied to by hand. It also ignores brackets and location suffixes in titles, matches company aliases (`profile/company_aliases.txt`, one line per company: `structure health = cotiviti`) and matches job ids found in links.
- Home shows the card "Applied manually today (N)". Applications show a small Manual tag on those rows. Leads hides a lead that matches a manual job by link or job id.

## Tests

```
python3 -m unittest tools/test_jh.py
cd os && python3 -m unittest test_manual_api test_job_finder test_post_finder
```
