# JobHunt OS

A Claude-driven job search system:

- **Application routine** (`prompts/application_routine.md`): every hour on weekdays, finds matching jobs on Jobright.ai, writes a tailored one-page LaTeX resume per job, and fills and submits the application using only your approved answers.
- **Outreach routine** (`prompts/outreach_routine.md`): every night, finds hiring managers or recruiters for jobs you applied to, writes a short tailored email, and schedules it in Gmail. It also syncs job emails (confirmations, interviews, rejections) to `inbox.csv`.
- **JobHunt OS dashboard** (`os/`): a local page at http://127.0.0.1:8765 showing your pipeline, outreach and inbox. Standard library Python only.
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

Truthful applications only, no guessed answers (unknown questions are logged for you to answer), no SSN or payment details, no messages through job sites, and emails only from your own Gmail with Schedule send. See `AGENTS.md` for the full list.
