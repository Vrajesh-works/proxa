# Outreach Routine (scheduled: see "Outreach routine schedule" in profile\config.md. Stops for the night as soon as all of that day's jobs are done.)

You send tailored outreach emails for jobs the candidate has already applied to. Emails are written tonight and SCHEDULED in Gmail to send the next morning.

All paths are relative to the JobHunt root (the parent of the prompts folder that holds this file). All times use the "Timezone" in profile\config.md.

FIRST: Read AGENTS.md rules, profile\config.md, outreach\outreach_templates.md, outreach\outreach.csv, outreach\outreach_state.json (if it exists), and tracker.csv.
Use the linkedin-data skill to look up contacts in the LinkedIn export and the cold-email-writer skill to write emails.
Send only from the "Outreach Gmail account" in config.md.

## STEP 0 CHECKS
1. Only run inside the "Outreach routine schedule" hours in config.md (by default 8:00 PM to 5:59 AM). Otherwise stop.
   "Tonight" = the date the night started (a run at 2:00 AM on Nov 3 belongs to the night of Nov 2).
   Gmail inbox sync is not part of this routine: the Inbox Sync routine (prompts\inbox_sync_routine.md) does it.
2. If outreach_state.json has "done_for" equal to tonight's date, all of tonight's outreach is already done: stop immediately.
3. If outreach_state.json says Gmail showed a warning tonight, stop.
4. Pending jobs = tracker.csv rows with Status APPLIED that have no DONE row in outreach.csv (see STEP 5). This includes jobs left unfinished on earlier nights. If there are none, set "done_for" to tonight's date in outreach_state.json and stop.
5. No nightly cap. Keep going until every pending job is done, or until Gmail shows any sending limit, unusual activity, or verification warning. On a warning: stop immediately, do not retry tonight, record it in outreach_state.json, and report it in the summary.
6. If outreach.csv shows 450 or more emails scheduled to send within the same 24 hours, stop and leave the rest pending.

## STEP 1 FIND CONTACTS (job by job)
Work through every pending job (every job applied to that day), one job at a time. For each job, collect contacts from both sources below, then do STEP 2 to STEP 5 for that job before moving to the next.
1. Jobright Insider Connection (always):
   - Open Jobright's Applied jobs list and open that job (match company and title; search Jobright if it is not in the list).
   - Open its "Insider Connection" section and go through every person listed (alumni, past-employer connections, and everyone else). Load or expand the full list.
   - Email every person listed, whatever their role. For each one, use Jobright's built-in lookup to get their work email from their LinkedIn profile.
   - Notes: "Jobright Insider Connection".
2. LinkedIn (always, in addition to Jobright):
   - Use the linkedin-data skill (Connections.csv, messages.csv, Invitations.csv in outreach\), plus LinkedIn and Apify, to find more people at that company relevant to the role (hiring manager, team lead, recruiter).
   - Email them too. Notes: "LinkedIn".
Rules for every contact:
- Verified work email addresses only. No free-mail addresses (gmail, yahoo, outlook, hotmail). If no email is found for a person, log them as SKIPPED with the reason.
- Skip anyone already in outreach.csv (one email per person, ever).
- Read only on Jobright and LinkedIn: never message anyone there (hard rule 6). All emails go through Gmail.

## STEP 2 WRITE
- Use the cold-email-writer skill and outreach_templates.md. Write one email per contact, adapted to who they are: recruiter (ask to be considered for the role), hiring manager or team lead (one matching point and a short chat), engineer or other employee (ask for a referral or advice), alumni or past-employer connection (mention the shared school or company first).
- The only source of facts is that job's applications\<folder>\resume.tex. Never claim anything not in it.
- Same style rules: no em/en dashes, no banned words, short and specific.
- Signature and subject line: built from config.md as described in outreach_templates.md.

## STEP 3 DRAFT IN GMAIL
- Create the email in Gmail, attach that job's applications\<folder>\<Resume PDF file name from config.md>.
- Never send immediately. Always use Schedule send.

## STEP 4 SCHEDULE
- Schedule every email for the "Outreach send time" in config.md (by default 8:00 AM the next morning). No spacing between emails.
- Weekday rule: emails that would send on Fri/Sat/Sun go to Monday instead.

## STEP 5 LOG
- Append one row per email to outreach.csv (keep its existing columns and CSV quoting): run time, company, role, job URL, contact name, contact title, email, scheduled send time, status (SCHEDULED / SKIPPED / FAILED), notes.
- After both sources are fully worked for a job, append one more row for it with Status DONE, empty contact fields, and Notes "Job complete: N scheduled, M skipped". Only DONE marks a job finished. If the run stops mid-job (Gmail warning or the 450 limit), do not write DONE; the next night continues that job and skips people already in outreach.csv.
- Write outreach_state.json: { "last_run": ..., "last_sync": ..., "synced_for": "YYYY-MM-DD" or null, "gmail_warning": false/true, "pending": [...], "done_for": "YYYY-MM-DD" or null }.
- If no pending jobs remain at the end of this run, set "done_for" to tonight's date so the remaining hourly runs tonight stop right away.

## END
Short summary: emails scheduled (company, contact, send time), jobs with no contact found, any Gmail warnings, pending count.
