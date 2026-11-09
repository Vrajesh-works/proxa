# JobHunt OS

A Claude-driven job search system:

- **Application routine** (`prompts/application_routine.md`): every hour on weekdays, finds matching jobs on Jobright.ai, writes a tailored one-page LaTeX resume per job, and fills and submits the application using only your approved answers.
- **Resume review** (`prompts/resume_review.md`, optional): with "Resume review before applying: Yes" in config.md, the application routine writes one resume at a time and waits a few minutes for your review instead of applying. You approve, reject or request changes in the dashboard (Applications > Needs you) or in a chat (from your phone via [aside-relay](docs/aside-relay-windows.md)), and approved jobs are applied right away or on the next run. With "Ask about unknown application questions: Yes", form questions the routine cannot answer are queued the same way; your answers go into answer_bank.md and the job is applied on the next run.
- **Outreach routine** (`prompts/outreach_routine.md`): every night, finds hiring managers or recruiters for jobs you applied to, writes a short tailored email, and schedules it in Outlook on the web from a separate outreach account (Gmail stays for applications: a free Gmail account gets blocked after a burst of cold emails).
- **Inbox sync routine** (`prompts/inbox_sync_routine.md`): every few hours, reads Gmail and the outreach Outlook inbox (read only) and logs job emails (confirmations, interviews, rejections, outreach replies) to `inbox.csv` for the dashboard. It runs on its own, so it keeps working while outreach is paused.
- **JobHunt OS dashboard** (`os/`): a local page at http://127.0.0.1:8765 showing your pipeline, outreach and inbox, where you also review resumes (approve, reject, or request a change that a headless Claude Code run applies and rebuilds) and answer queued application questions. Standard library Python only; changes need the `claude` CLI.
- **Skills** (`skills/`): resume-writer, cold-email-writer and linkedin-data.

![JobHunt OS dashboard (demo data)](docs/dashboard.png)

## Setup

1. Clone this repo.
2. Open the folder in Claude Code (or another Claude app that reads `CLAUDE.md` / `AGENTS.md`).
3. Say: **"Set me up."**

Claude follows `SETUP.md`. It checks your tools (Python, MiKTeX/pdflatex, browser access), asks for your resume, interviews you, and creates your private files: `profile/config.md`, resume template, projects, answer bank, logs. Then it helps you schedule the two routines.

## Privacy

`.gitignore` is an allowlist. Only the shared system files are tracked. Your profile, answers, resumes, job logs, LinkedIn export and dashboard state stay on your machine. The `*.example.*` files show the format of each private file.

## Ground rules the routines follow

Truthful applications only, no guessed answers (unknown questions are logged for you to answer), no SSN or payment details, no messages through job sites, and outreach emails only from your own outreach inbox with Schedule send, spaced 2 minutes apart under a daily cap. See `AGENTS.md` for the full list.
