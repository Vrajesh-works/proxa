# JobHunt Setup (for Claude)

Follow this when profile\config.md does not exist (a fresh clone), or when the user asks to set up or redo setup.
Goal: interview the user, then create every private file so both routines can run. Paths are relative to the JobHunt root (the folder holding AGENTS.md).

## Rules for setup
- Ask, never guess. Every fact in a private file comes from the user or from a file they gave you. If they skip a question, leave the [ ] placeholder and list it at the end.
- Ask in small rounds (a few related questions at a time, using the question tool when available). Offer sensible defaults from the *.example.* files.
- Before each round, say in one line what the answers are used for.
- Never commit or push private files. They are gitignored on purpose; never use `git add -f` on them.
- Writing style for everything you write: no em dashes or en dashes; none of the banned words in AGENTS.md.
- If a private file already exists, show what is there and ask before overwriting it.

## Step 1: Explain and check tools
Tell the user in a few lines what JobHunt does (an hourly application routine on Jobright.ai, a nightly email outreach routine, and a local dashboard) and that all their data stays in gitignored files on this machine.
Check, and help install what is missing:
- Python 3 (`python --version`), used by the dashboard and the LinkedIn helper.
- A LaTeX build with pdflatex (MiKTeX on Windows). Find the full pdflatex path for config.md.
- pdfinfo (poppler, bundled with MiKTeX or installed separately), used to check the built PDF.
- Browser access for Claude (a browser tool or extension that can use the user's logged-in Jobright, Gmail, outreach inbox and LinkedIn tabs). The routines cannot run without it.
- Accounts: Jobright.ai with job filters already saved, an email account for outreach (ideally separate from the application Gmail, for example a school Outlook account), and optionally Apify for contact lookups.

## Step 2: Resume source
Ask for their current resume (PDF, DOCX, LaTeX, or pasted text) and their GitHub or portfolio link. Read it fully. Use it to pre-fill answers in the next steps, and confirm anything you inferred.

## Step 3: profile\config.md
Copy profile\config.example.md to profile\config.md and fill every section with the user:
- Identity and contact: full name, first name, home city and state, timezone, email, phone, LinkedIn, GitHub. Resume PDF file name defaults to First_Last_Resume.pdf.
- Accounts and tools: job source, outreach email account, where saved logins live, other inboxes for verification codes, pdflatex path, expected PDF Producer (run pdfinfo on a test build to read it).
- Schedule and limits: when the application routine runs, cutoff, daily goal, when outreach runs and when emails send. Defaults are in the example.
- Job filters: what to skip, degree fit, titles to never apply to, and what not to skip for.
- Identity facts: education summary and work authorization.
- Resume structure: each company in resume order, bullets per company, which one is primary (most recent, mirrors the JD) and which is support, and how many projects with how many bullets each. Total bullets must fit on one page; about 19 experience bullets plus 2 projects of 3 fits the template.
- Resume rules specific to me, Application form reminders, Outreach notes: ask, and leave them empty if the user has none.
Keep every setting as a `- Key: value` line. The dashboard reads First name, Resume PDF file name and Daily application goal from it.

## Step 4: profile\resume_template.tex
Copy profile\resume_template.example.tex to profile\resume_template.tex. Fill only the fixed facts: name, phone, email, LinkedIn, GitHub, home location, education lines, and for each company its title, dates, name and location. Make each company's \resumeItem{} count match "Resume structure" in config.md (keep the 2-line bullet markers spread across each role as in the example). Set the project GitHub links to the user's account. Leave all bullets empty: the resume-writer skill fills them per job.
Confirm company names, titles and dates with the user. The routines never change them later.

## Step 5: profile\company-projects.md
Copy profile\company-projects.example.md. Interview the user about each company: role and team, 1 to 3 real projects, what they personally built, tech, domain, results. Push for specifics they can defend in an interview. Add any "use only when" rule they want, and mirror it in config.md "Resume rules specific to me".

## Step 6: profile\Projects.tex
Copy profile\Projects.example.tex. Add every personal project the user wants available: title, tech stack, GitHub URL, 3 bullets each. Use their repos and READMEs if they share them, rewritten in first person (never copied).

## Step 7: profile\answer_bank.md
Copy profile\answer_bank.example.md and go through it section by section: contact, work authorization (including questions the routine must never answer on its own), education, experience, preferences, how they heard about the job, voluntary self-identification (always offer "Decline to self-identify"), and other common questions. This file is the only source of application answers, so be thorough.
profile\resume-bullet-library.md is shared and generic. Use it as is unless the user wants changes.

## Step 8: Data files and folders
Create these with header rows only (exact headers, UTF-8, no BOM):
- tracker.csv: `Run time,Company,Title,URL,Posted,Match score,Status,Fit summary,Edits made,Resume PDF,Notes`
- inbox.csv: `Synced at,Email date,From,Subject,Company,Role,Job URL,Type,Summary,Gmail link`
- outreach\outreach.csv: `Run time,Company,Role,Job URL,Contact name,Contact title,Contact email,Scheduled send time,Status,Notes`
- MEMORY.md: copy of MEMORY.example.md
- Empty folders: applications\, jds\
Do not create outreach\outreach_state.json, inbox_state.json or os\overrides.json; the routines and the dashboard create them.

## Step 9: LinkedIn export (for outreach)
Tell the user how to get it: LinkedIn > Settings > Data privacy > Get a copy of your data > pick Connections, Messages and Invitations > request. When it arrives, put Connections.csv, messages.csv and Invitations.csv in outreach\. Outreach works without it but finds fewer contacts.

## Step 10: Test build
Build a test resume to prove the toolchain works: fill profile\resume_template.tex's empty bullets with placeholder text in a scratch copy outside the repo, compile it with the configured pdflatex and the -jobname from config.md, and confirm one page and the expected Producer with pdfinfo. Delete the scratch copy.
Then start the dashboard (`JobHunt OS.bat` on Windows, or `python os\server.py`) and confirm http://127.0.0.1:8765 greets the user by first name.

## Step 11: Schedule the routines
Help the user create three scheduled tasks in their Claude app or harness, using the schedules from config.md:
- Application: "Read <JobHunt root>\prompts\application_routine.md and follow it exactly."
- Outreach: "Read <JobHunt root>\prompts\outreach_routine.md and follow it exactly."
- Inbox sync: "Read <JobHunt root>\prompts\inbox_sync_routine.md and follow it exactly." (read-only Gmail and outreach inbox check that feeds the dashboard's Inbox; it keeps working while outreach is paused)
Suggest a supervised first run of the application routine so the user can watch one application end to end.
If the user turned on "Resume review before applying" and wants to review from their phone, and their harness is Aside on Windows, walk them through docs\aside-relay-windows.md (optional).

## Step 12: Wrap up
Run `git status` and confirm no private file shows up (only shared files may appear). List anything left as [ ] and which file it is in. Remind the user that new questions from runs appear under "Questions for the candidate" and should be added to answer_bank.md.
