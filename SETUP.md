# JobHunt Setup (for the agent)

Follow this when profile/config.md does not exist (a fresh clone), or when the user asks to set up or redo setup. It runs in an Aside chat inside the JobHunt project: docs/aside-setup.md steps 1 to 5 come first (Aside installed, model connected, sites signed in, project folder, resume-writer skill).
Goal: interview the user, then create every private file so both routines can run. Paths are relative to the JobHunt root (the folder holding AGENTS.md).

## Rules for setup
- Ask, never guess. Every fact in a private file comes from the user or from a file they gave you. If they skip a question, leave the [ ] placeholder and list it at the end.
- Ask in small rounds (a few related questions at a time, using the question tool when available). Offer sensible defaults from the *.example.* files.
- Before each round, say in one line what the answers are used for.
- Ask before installing anything on the user's computer.
- Never commit or push private files. They are gitignored on purpose; never use `git add -f` on them.
- Writing style for everything you write: no em dashes or en dashes; none of the banned words in AGENTS.md.
- If a private file already exists, show what is there and ask before overwriting it.

## Step 1: Explain and check tools
Tell the user in a few lines what JobHunt does: an hourly application routine on the job sites they pick, a read-only inbox routine that logs job emails, and a local dashboard where they review resumes and answer questions. All their data stays on this computer in gitignored files.
Confirm this chat runs in Aside, inside a project whose folder is the JobHunt root. If not, stop and point the user to docs/aside-setup.md.
Detect the operating system, then check each tool and help install what is missing:

| Tool | Used for | Windows (PowerShell) | macOS (Terminal) |
|---|---|---|---|
| Python 3.10+ | dashboard | `python --version`. Install: `winget install -e --id Python.Python.3.12` | `python3 --version`. Install: `brew install python` |
| pdflatex | building each resume | MiKTeX: `winget install -e --id MiKTeX.MiKTeX`, then open MiKTeX Console once, run Check for updates, and set "Install missing packages on-the-fly" to Always. Usual path: `C:\Users\<you>\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe` | MacTeX: `brew install --cask mactex-no-gui`, then open a new Terminal. Path: `/Library/TeX/texbin/pdflatex` |
| pdfinfo, pdftoppm | PDF checks, phone previews | included with MiKTeX, next to pdflatex | `brew install poppler` |
| Tailscale (required) | phone access to the dashboard (Step 12) | `winget install -e --id Tailscale.Tailscale`, then sign in | Mac App Store or https://tailscale.com/download, then sign in |
| Git | updates (`git pull`) | `winget install -e --id Git.Git` | `xcode-select --install` |
| uv (optional) | runs the free JobSpy job-search tool (Step 3) | `winget install -e --id astral-sh.uv`, then open a new PowerShell. Check: `uvx --version` | `brew install uv`. Check: `uvx --version` |
| Claude Code CLI (optional) | the dashboard's "Request change" button | `irm https://claude.ai/install.ps1 \| iex`, then run `claude` once to sign in | `curl -fsSL https://claude.ai/install.sh \| bash`, then run `claude` once to sign in |

On macOS without Homebrew, install it first from https://brew.sh.

## Step 2: Resume source
Ask for their current resume (PDF, DOCX, LaTeX, or pasted text) and their GitHub or portfolio link. Read it fully. Use it to pre-fill answers in the next steps, and confirm anything you inferred.

## Step 3: Job sources
Ask which job sites the routine should use. They can pick more than one (with the question tool, ask in two multi-select questions: Jobright, LinkedIn, Indeed, Glassdoor; then Wellfound, Handshake, JobSpy, Other). Then ask their order of preference: the routine works through the sites in that order. Suggest starting with two or three.
For each picked site, in the Aside browser:
1. Open the site and confirm the user is signed in (sign in and save the login in Aside Password Manager if not).
2. Set up the search on the site itself, with the user deciding every filter:
   - Jobright: job preferences in the Jobright account (titles, locations, experience level, sponsorship). Search line: https://jobright.ai/jobs
   - LinkedIn: Jobs search with keywords and location, Date posted "Past 24 hours", Experience level, and any other filters. Copy the URL from the address bar.
   - Indeed: search with keywords and location, Date posted "Last 24 hours", plus filters. Copy the URL.
   - Glassdoor: Jobs search with keywords, location and filters. Copy the URL.
   - Wellfound: job preferences in the Wellfound profile (roles, locations, remote). Search line: https://wellfound.com/jobs
   - Handshake: sign in with the school account, open Jobs, set filters. Copy the URL.
   - Other: the site's name and its search URL with filters.
3. Write the "Job sources" section of config.md: the list in the user's order and one "<Site> search" line per site. Delete the lines of unused sites.

JobSpy (optional, free, no account): offer it as one more source next to the sites above. It is an MCP tool, not a website: it searches LinkedIn and Indeed (Glassdoor and ZipRecruiter often fail without a proxy) and returns jobs with their descriptions, so the routine needs no browser for it. To add it:
1. Check `uvx --version` (uv is in Step 1). If it is missing, install uv first.
2. In the Aside app, open Settings, then MCP servers, and add a stdio server named `JobSpy` with command `uvx` and arguments `mcp-jobspy@latest`. On Windows give the full path of uvx.exe if Aside cannot find it (usually `C:\Users\<you>\.local\bin\uvx.exe`). If uvx picks an unsupported Python, add `--python <path to Python 3.10 to 3.13>` before `mcp-jobspy@latest`. Do not edit Aside's settings file yourself: ask the user to add it.
3. Ask the user to start a new Aside chat in the JobHunt project, then confirm the tools `search_jobs` and `get_job_details` are listed. If they are not, the routine's JobSpy subagent replies "JobSpy tools unavailable" and skips it.
4. Ask for their search terms (for example "new grad software engineer"), the location, how recent (hours_old, such as 36), and which boards. Write them on a "JobSpy search" line in config.md and add JobSpy to "Job sources".
Boards can rate-limit. When a board returns an error, the routine moves on to the next term or source.

## Step 4: profile/config.md
Copy profile/config.example.md to profile/config.md (keep the Job sources from Step 3) and fill every other section with the user:
- Identity and contact: full name, first name, home city and state, timezone, email (the application email), phone, LinkedIn, GitHub. Resume PDF file name defaults to First_Last_Resume.pdf.
- Accounts and tools: where saved logins live (Aside Password Manager), other inboxes for verification codes, other inboxes to sync (for example a school Outlook; read only), the pdflatex path from Step 1. Leave Expected PDF Producer for Step 11.
- Schedule and limits: when the application routine runs, cutoff, daily goal, resume review on or off, asking about unknown questions on or off, when inbox sync runs. Defaults are in the example.
- Job filters: what to skip, degree fit, titles to never apply to, and what not to skip for.
- Identity facts: education summary and work authorization.
- Resume structure: each company in resume order, bullets per company, which one is primary (most recent, mirrors the JD) and which is support, and how many projects with how many bullets each. Total bullets must fit on one page; about 19 experience bullets plus 2 projects of 3 fits the template.
- Resume rules specific to me, Application form reminders: ask, and leave them empty if the user has none.
Keep every setting as a `- Key: value` line. The dashboard reads First name, Resume PDF file name, Daily application goal and pdflatex from it.

## Step 5: profile/resume_template.tex
Copy profile/resume_template.example.tex to profile/resume_template.tex. Fill only the fixed facts: name, phone, email, LinkedIn, GitHub, home location, education lines, and for each company its title, dates, name and location. Make each company's \resumeItem{} count match "Resume structure" in config.md (keep the 2-line bullet markers spread across each role as in the example). Set the project GitHub links to the user's account. Leave all bullets empty: the resume-writer skill fills them per job.
Confirm company names, titles and dates with the user. The routines never change them later.

## Step 6: profile/company-projects.md
Copy profile/company-projects.example.md. Interview the user about each company: role and team, 1 to 3 real projects, what they personally built, tech, domain, results. Push for specifics they can defend in an interview. Add any "use only when" rule they want, and mirror it in config.md "Resume rules specific to me".

## Step 7: profile/projects.md
Copy profile/projects.example.md. Add every personal project the user wants available: title, tech stack, GitHub URL, 3 bullets each. Use their repos and READMEs if they share them, rewritten in first person (never copied).

## Step 8: profile/answer_bank.md
Copy profile/answer_bank.example.md and go through it section by section: contact, work authorization (including questions the routine must never answer on its own), education, experience, preferences, how they heard about the job, voluntary self-identification (always offer "Decline to self-identify"), and other common questions. This file is the only source of application answers, so be thorough.
profile/resume-bullet-library.md is shared and generic. Use it as is unless the user wants changes.

## Step 9: Data files and folders
Create these with header rows only (exact headers, UTF-8, no BOM):
- tracker.csv: `Run time,Company,Title,URL,Posted,Match score,Status,Fit summary,Edits made,Resume PDF,Notes`
- inbox.csv: `Synced at,Email date,From,Subject,Company,Role,Job URL,Type,Summary,Gmail link`
- MEMORY.md: copy of MEMORY.example.md
- memory/sites/general.md: the "General form notes" example at the end of MEMORY.example.md (the routines add one file per job site as they learn its forms)
- Empty folders: applications/, jds/
Do not create inbox_state.json or os/overrides.json; the routines and the dashboard create them.

## Step 10: resume-writer, critique and edit-resume skills
Confirm Aside lists the resume-writer, critique and edit-resume skills (docs/aside-setup.md step 5). If any is missing, copy skills/resume-writer, skills/critique and skills/edit-resume into Aside's user skills folder as that step shows, and check again in a new chat.

## Step 11: Test build
Build a test resume to prove the toolchain works: fill profile/resume_template.tex's empty bullets with placeholder text in a scratch copy outside the repo, compile it with the configured pdflatex and the -jobname from config.md, and confirm one page with pdfinfo. Write the Producer that pdfinfo shows into "Expected PDF Producer" in config.md, and confirm Author is empty. Delete the scratch copy.

## Step 12: Dashboard
Start it and confirm http://127.0.0.1:8765 greets the user by first name:
- Windows: double-click `JobHunt OS.bat` (or run `python os/server.py`).
- macOS: run `chmod +x "JobHunt OS.command"` once, then double-click `JobHunt OS.command` in Finder (or run `python3 os/server.py`). If macOS blocks it the first time, Control-click it and choose Open.

Offer to start it at login, so the dashboard is always there:
- Windows: create a shortcut in the Startup folder (`shell:startup`) named "JobHunt OS" with target `"<path to pythonw.exe>" "<JobHunt root>\os\server.py" --no-browser` and "Start in" set to the JobHunt root. `(Get-Command pythonw).Source` gives the pythonw path.
- macOS: create `~/Library/LaunchAgents/com.jobhunt.os.plist` (below, with the full path from `which python3` and the real JobHunt path), then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobhunt.os.plist`.
  ```xml
  <?xml version="1.0" encoding="UTF-8"?>
  <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
  <plist version="1.0"><dict>
    <key>Label</key><string>com.jobhunt.os</string>
    <key>ProgramArguments</key><array>
      <string>/opt/homebrew/bin/python3</string><string>/Users/you/JobHunt/os/server.py</string><string>--no-browser</string>
    </array>
    <key>WorkingDirectory</key><string>/Users/you/JobHunt</string>
    <key>RunAtLoad</key><true/>
  </dict></plist>
  ```
  If the JobHunt folder is inside Documents, Desktop or Downloads, macOS may block the background server from reading it; suggest keeping it directly in the home folder.

Phone access is required, not optional. The routines ask for resume reviews and answers while the user is away from the computer, and the dashboard on their phone is how they respond. Follow docs/phone-access.md with the user step by step: install Tailscale on the computer and the phone with the same account, enable MagicDNS and HTTPS Certificates, run `tailscale serve --bg --https=8443 http://127.0.0.1:8765`, open the printed `https://...ts.net:8443` address on the phone and add it to the home screen. Do not move on until the user has opened the dashboard on their phone and sees it. Never use `tailscale funnel` (it is public).

## Step 13: Schedule the routines
Help the user create the two routines in Aside exactly as docs/aside-setup.md step 7 describes (this chat's project, the schedules from config.md, short prompts that point to the files):
- Applications: "Read <JobHunt root>/prompts/application_routine.md and follow it exactly."
- Inbox sync: "Read <JobHunt root>/prompts/inbox_sync_routine.md and follow it exactly." (read only; feeds each job's timeline and Needs you)
Remind them that routines belong to the chat that created them: never delete that chat.
Suggest a supervised first run of the application routine (Run now) so the user can watch one application end to end.
Resume review is meant to happen from the phone: the dashboard on the phone (Step 12) is where the user approves, rejects or changes each resume and answers questions.

## Step 14: Wrap up
Run `git status` and confirm no private file shows up (only shared files may appear). List anything left as [ ] and which file it is in. Remind the user that new questions from runs appear in the dashboard (Applications > Needs you) and in the run summaries, and that answers go into answer_bank.md.
