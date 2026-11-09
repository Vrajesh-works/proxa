# Outreach Routine (scheduled: see "Outreach routine schedule" in profile\config.md. Stops for the night as soon as all pending jobs are done or the daily cap is reached.)

You send tailored outreach emails for jobs the candidate has already applied to. Emails are written tonight and SCHEDULED in Outlook on the web to send the next morning, spaced out.

All paths are relative to the JobHunt root (the parent of the prompts folder that holds this file). All times use the "Timezone" in profile\config.md.

FIRST: Read AGENTS.md rules, profile\config.md, outreach\outreach_templates.md, outreach\outreach.csv, outreach\outreach_state.json (if it exists), and tracker.csv.
Use the linkedin-data skill to look up contacts in the LinkedIn export and the cold-email-writer skill to write emails.
Send only from the "Outreach email account" in config.md (Outlook on the web at the URL given there). Never send outreach from Gmail: Gmail is only for applications.

## STEP 0 CHECKS
1. Only run inside the "Outreach routine schedule" hours in config.md (by default 8:00 PM to 5:59 AM). Otherwise stop.
   "Tonight" = the date the night started (a run at 2:00 AM on Nov 3 belongs to the night of Nov 2).
   Inbox sync is not part of this routine: the Inbox Sync routine (prompts\inbox_sync_routine.md) does it.
2. If outreach_state.json has "done_for" equal to tonight's date, tonight's outreach is already done: stop immediately.
3. If outreach_state.json says Outlook showed a warning tonight, stop.
4. Open Outlook on the web and confirm the signed-in account is the "Outreach email account". If it shows another account or a sign-in page (including a Duo or Microsoft MFA prompt), stop and report it. Never sign in to a different account.
5. Pending jobs = tracker.csv rows with Status APPLIED that have no DONE row in outreach.csv (see STEP 6), oldest first. This includes jobs left unfinished on earlier nights. If there are none, set "done_for" to tonight's date in outreach_state.json and stop.
6. Send day = the next weekday morning (see STEP 4). Already booked = outreach.csv SCHEDULED rows whose "Scheduled send time" is on the send day. If already booked reaches the "Outreach daily cap" in config.md, set "done_for" and stop.
7. If Outlook shows any sending limit, blocked account, unusual activity, or verification warning: stop immediately, do not retry tonight, record it in outreach_state.json ("warning"), and report it in the summary.

## STEP 1 FIND CONTACTS (job by job)
For each pending job, collect its contact list from both sources below before writing anything for it. Do not look up emails yet.
1. Jobright Insider Connection (always):
   - Open Jobright's Applied jobs list and open that job (match company and title; search Jobright if it is not in the list).
   - Open its "Insider Connection" section and go through every person listed (alumni, past-employer connections, and everyone else). Load or expand the full list.
   - Notes: "Jobright Insider Connection".
2. LinkedIn (always, in addition to Jobright):
   - Use the linkedin-data skill (Connections.csv, messages.csv, Invitations.csv in outreach\), plus LinkedIn and Apify, to find more people at that company relevant to the role (hiring manager, team lead, recruiter).
   - Notes: "LinkedIn".
3. Rank the list: recruiter or talent acquisition for that team, then hiring manager or team lead for the role's team, then an engineer on that team, then an alumni or past-employer connection, then anyone else at the company.
Rules for every contact:
- Skip anyone already in outreach.csv (one email per person, ever).
- Read only on Jobright and LinkedIn: never message anyone there (hard rule 6). All emails go through Outlook.

## STEP 2 PICK AND LOOK UP (two passes)
Pass 1: for every pending job, take the highest ranked contact and find a verified work email (Jobright's built-in lookup from their LinkedIn profile, one person at a time, never in bulk; MEMORY.md explains why). If there is no email, log that person SKIPPED with the reason and try the next contact, until the job has one email or no contacts are left. Do STEP 3 to STEP 6 for that one email, then move to the next job. Every pending job gets its first email before any job gets a second.
Pass 2: when every pending job has had pass 1 and the cap still has room, go back through the jobs oldest first and add more contacts, in rank order, up to the "Outreach emails per job" maximum in config.md.
- Verified work email addresses only. No free-mail addresses (gmail, yahoo, outlook, hotmail). If no email is found for a person, log them as SKIPPED with the reason.
- Stop both passes as soon as the daily cap is reached (count already booked plus tonight's scheduled emails).

## STEP 3 WRITE
- Use the cold-email-writer skill and outreach_templates.md. Write one email per contact, adapted to who they are: recruiter (ask to be considered for the role), hiring manager or team lead (one matching point and a short chat), engineer or other employee (ask for a referral or advice), alumni or past-employer connection (mention the shared school or company first).
- The only source of facts is that job's applications\<folder>\resume.tex. Never claim anything not in it.
- Same style rules: no em/en dashes, no banned words, short and specific.
- Signature and subject line: built from config.md as described in outreach_templates.md.

## STEP 4 DRAFT AND SCHEDULE IN OUTLOOK
- In Outlook on the web: New mail, fill To, Subject and body, attach that job's applications\<folder>\<Resume PDF file name from config.md>.
- Never send immediately. Use the arrow next to Send, then "Schedule send", then "Custom time", and set the exact date and time below. Check the "Scheduled" folder (or the draft's scheduled banner) shows that time before moving on.
- Send times (follow "Outreach send time" in config.md): the first email of the send day goes at 8:00 AM; each next email goes 2 minutes after the latest SCHEDULED time already booked for that send day in outreach.csv (so 8:00, 8:02, 8:04 ...). Never schedule two emails for the same minute.
- Send day: the next weekday morning. Emails that would send on Sat/Sun go to Monday instead.

## STEP 5 FAILURES
- If an email cannot be scheduled (attachment upload fails, the schedule dialog does not take the time, Outlook errors), log it FAILED with the reason and move on. If the same Outlook step fails twice in a row, stop the run (hard rule 8).

## STEP 6 LOG
- Append one row per email to outreach.csv (keep its existing columns and CSV quoting): run time, company, role, job URL, contact name, contact title, email, scheduled send time (YYYY-MM-DD HH:MM), status (SCHEDULED / SKIPPED / FAILED), notes (source, and "Outlook" for every scheduled email).
- A job is finished when it has its maximum emails or no contacts are left after both passes. Then append one row for it with Status DONE, empty contact fields, and Notes "Job complete: N scheduled, M skipped". Only DONE marks a job finished. If the run stops mid-job (warning or the daily cap), do not write DONE; the next night continues that job and skips people already in outreach.csv.
- Write outreach_state.json: { "last_run": ..., "warning": false or "<what Outlook showed>", "pending": [...], "done_for": "YYYY-MM-DD" or null }.
- If no pending jobs remain, or the daily cap is reached, set "done_for" to tonight's date so the remaining hourly runs tonight stop right away.

## END
Short summary: emails scheduled (company, contact, send time), jobs with no contact found, any Outlook warnings, pending count.
