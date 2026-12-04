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

## Job sources
The application routine uses every site in "Job sources", in that order. Sign in to each one in the Aside browser first. Set the search filters you want on the site itself and paste the resulting search URL below; the routine never changes your filters.
Supported: Jobright, LinkedIn, Indeed, Glassdoor, Wellfound, Handshake, JobSpy, Other. Delete the search lines of sites you do not use.
- Job sources: Jobright, LinkedIn
- Jobright search: https://jobright.ai/jobs (uses the job preferences saved in your Jobright account)
- LinkedIn search: https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20States&f_TPR=r86400
- Indeed search: [Indeed search URL with your filters, e.g. https://www.indeed.com/jobs?q=software+engineer&l=United+States&fromage=1]
- Glassdoor search: [Glassdoor Jobs search URL with your filters]
- Wellfound search: https://wellfound.com/jobs (uses the job preferences saved in your Wellfound profile)
- Handshake search: [Jobs search URL from your school's Handshake, with your filters]
- JobSpy search: [optional, needs the free JobSpy MCP (SETUP.md Step 3). The search_jobs tool, not a website. e.g. Terms: "new grad software engineer", "junior backend developer"; location United States; hours_old 36; sites linkedin, indeed; results_wanted 15 per term]
- Other job sites: [none, or "Site name: search URL", separated by semicolons]

## Accounts and tools
- Saved logins: Aside Password Manager (fills job portal logins without showing the passwords to the agent)
- Other inboxes for verification codes: [none, or e.g. a school Outlook inbox]
- Other inboxes to sync: [none, or e.g. alex.example@school.edu (Outlook on the web, https://outlook.cloud.microsoft)]. Read only, by the Inbox Sync routine, besides the Email above.
- pdflatex: [full path. Windows (MiKTeX): C:\Users\<you>\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe. macOS (MacTeX): /Library/TeX/texbin/pdflatex]
- Expected PDF Producer: [what pdfinfo shows after a test build: "MiKTeX pdfTeX-..." on Windows, "pdfTeX-..." on macOS]

## Schedule and limits
- Application routine schedule: hourly, Monday to Friday, 8:00 AM to 7:00 PM (cron 0 8-19 * * 1-5)
- Application cutoff: 8:00 PM (no new application after this)
- Daily application goal: 50
- Resume review before applying: No (Yes = resumes wait for your approval in the dashboard, or in a review chat that follows prompts/resume_review.md)
- Max resumes waiting for review: 20
- Review wait per resume: 10 minutes (the routine writes one resume, waits this long for the review, then moves on to the next job)
- Ask about unknown application questions: No (Yes = the routine queues questions it cannot answer for you to answer in the dashboard or the review chat, instead of saving the job for manual)
- Inbox sync schedule: every 3 hours from 8:00 AM, last run 11:00 PM, every day (cron 0 8-23/3 * * *); read only

## Job filters
- Skip: senior, 4+ years, security clearance, citizen-only, non-software roles
- Degree fit: [your degrees and graduation dates]. Skip roles requiring a graduation year or degree that does not fit.
- Never apply to: [role titles to always skip]
- Do not skip for: [e.g. "no sponsorship", if that does not affect you]
- Finder max years: 3 (the most years of experience you can show; the Leads Refresh button drops jobs and posts that ask for more)
- Post categories: Engineering, Frontend, Backend, DevOps (the public board jobboardpage.com groups LinkedIn hiring posts by these role categories; Refresh reads them with your "Finder roles", "Finder exclude titles", "Finder location" and "Finder skip companies"; others: AI/ML, Data, QA, Security, Design, Product, Marketing, Sales, Support, Finance, Legal, Recruiting, Healthcare, Operations, Executive, Other)
- Post max age hours: 72 (only posts newer than this)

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

## Resume checks
Read by `python tools/jh.py check-resume` (the gate before a resume goes to review). Each line turns on one check; delete a line or write Off to turn it off. Lists use ";" between items. Add a "Line pattern" column to the Resume structure table (for example 2,2,1) to also check how many lines each bullet takes.
- Banned resume words: [words or phrases never allowed in a bullet, e.g. so; 99.9%]
- Job titles that may change: [Company (must end with "Intern")], or None
- Max uses of one opening word: 3
- First bullets of the first two jobs start differently: Yes
- Joined opening verbs: Not allowed
- Max bold uses of one keyword: 2
- Bold keywords per bullet: 1-3
- Min items per skills line: 3
- Version numbers in skills: Not allowed
- One backend language per job: Yes
- One-line bullet min fill: 0.80

## Application form reminders
- [Personal form pitfalls, e.g. school dropdowns with similar names, clearing an autofilled current company]
