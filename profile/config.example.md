# Candidate Config

Personal settings read by AGENTS.md, the routines, the skills and the dashboard. PRIVATE: SETUP.md copies this template to profile/config.md (gitignored) and fills it in. Never commit config.md.
Format: keep every setting as a `- Key: value` line (the dashboard parses them).

## Identity and contact
- Full name: Alex Example
- First name: Alex
- Resume PDF file name: Alex_Example_Resume.pdf
- Home location: Seattle, WA
- Timezone: America/Los_Angeles
- Email: alex.example@gmail.com
- Phone: 555-555-0100
- LinkedIn URL: https://www.linkedin.com/in/alex-example/
- GitHub URL: https://github.com/alex-example

## Accounts and tools
- Job source: Jobright.ai Jobs list, https://jobright.ai/jobs, using the filters already saved there
- Outreach email account: alex.example@school.edu (Outlook on the web, https://outlook.cloud.microsoft). Use a separate account from the application Email if you can: a free Gmail account gets blocked after a burst of cold emails. Gmail on the web also works.
- Saved logins: [password manager or browser vault the agent can use]
- Other inboxes for verification codes: [none, or e.g. a school Outlook inbox]
- pdflatex: [full path to pdflatex.exe, e.g. C:\Users\<you>\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe]
- Expected PDF Producer: MiKTeX pdfTeX

## Schedule and limits
- Application routine schedule: hourly, Monday to Friday, 8:00 AM to 7:00 PM (cron 0 8-19 * * 1-5)
- Application cutoff: 8:00 PM (no new application after this)
- Daily application goal: 50
- Resume review before applying: No (Yes = resumes wait for your approval in a review chat that follows prompts\resume_review.md)
- Max resumes waiting for review: 20
- Review wait per resume: 10 minutes (the routine writes one resume, waits this long for the review, then moves on to the next job)
- Ask about unknown application questions: No (Yes = the routine queues questions it cannot answer for you to answer in the review chat, instead of Liking the job)
- Outreach routine schedule: hourly from 8:00 PM, last run 5:00 AM (cron 0 20-23,0-5 * * *)
- Outreach send time: from 8:00 AM the next weekday morning, one email every 2 minutes (never all at the same minute)
- Outreach daily cap: 100 emails per send day
- Outreach emails per job: at least 1, at most 3
- Inbox sync schedule: every 3 hours from 8:00 AM, last run 11:00 PM, every day (cron 0 8-23/3 * * *); read only, runs even while the outreach routine is paused

## Job filters
- Skip: senior, 4+ years, security clearance, citizen-only, non-software roles
- Degree fit: [your degrees and graduation dates]. Skip roles requiring a graduation year or degree that does not fit.
- Never apply to: [role titles to always skip]
- Do not skip for: [e.g. "no sponsorship", if that does not affect you]

## Identity facts (quick reference; full answers in answer_bank.md)
- Education: [degree, school, graduation or expected date]
- Work authorization: [status]. Sponsorship needed: [Yes/No].

## Resume structure (must match resume_template.tex)
Experience in resume order. Bullet counts are locked.

| # | Company | Bullets | Treatment |
|---|---|---|---|
| 1 | Company A | 7 | primary: most recent role, mirrors the JD |
| 2 | Company B | 6 | support: reinforces the primary story |
| 3 | Company C | 4 | other |

- Projects on resume: 2, with 3 bullets each

## Resume rules specific to me
- [Optional extra rules, e.g. which company project to use by default and when to use another one]

## Application form reminders
- [Personal form pitfalls, e.g. school dropdowns with similar names, clearing an autofilled current company]

## Outreach notes
- Topics or projects to highlight when relevant: [ ]
- Anything to never mention: [ ]
