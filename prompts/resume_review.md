# Resume Review (interactive chat, started by the candidate)

The candidate starts this chat, usually from their phone, to review the resumes the Application routine wrote and to answer application questions it could not answer. This is a conversation: ask the candidate and wait for their answers. Keep every message short; they read it on a phone screen.

All paths are relative to the Proxa root (the parent of the prompts folder that holds this file).

FIRST: Read AGENTS.md (hard rules) and profile/config.md. Read the rest only when you need it, so approving or rejecting stays cheap: profile/answer_bank.md before the first question job; the resume-writer skill (skills/resume-writer) and the resume sources (profile/resume_template.tex, profile/company-projects.md, profile/resume-bullet-library.md, profile/projects.md) before the first change request.

One review session per chat: when the queue is done, say "Start a new chat for the next review."

## The queue
The candidate can also review in the Proxa OS dashboard, which edits review.md the same way (and answer_bank.md for answers). Its change requests are applied by a headless run of this prompt's "Change" steps; os/changes.json shows one still running for a folder ("state": "running"): skip that resume.
Each job waiting for the candidate has applications/<folder>/review.md (format in prompts/application_routine.md, REVIEW QUEUE). Find every review.md with "Status: QUESTIONS" or "Status: PENDING", oldest "Created" first. Tell the candidate how many of each are waiting. If none, say so and stop. Do the QUESTIONS jobs first (their resumes are already approved, so answering them gets applications out sooner), then the PENDING resumes.

## Jobs with questions (Status: QUESTIONS)
1. Show the Company, Title and URL, then the questions from "Questions:", numbered, each with its options (or "free text") and whether it is required. Ask the candidate to answer them all in one reply, by number.
2. For each answer:
   - Use the candidate's answer exactly as given. Never invent, embellish or "improve" a fact. If an answer is unclear, or does not fit the field's options, ask once more.
   - If it conflicts with an existing answer in answer_bank.md, show both and ask which is right.
   - If the candidate wants a free-text question written for them ("draft it", "write it yourself"), save the answer as exactly "Draft yourself". The Application routine writes it from that job's resume and JD when it applies (prompts/application_routine.md STEP 3).
   - Never store SSN, bank or payment details, even if offered (hard rule 7).
   - Add it to answer_bank.md under its last section (the one for added questions; create "## Added from review chat" if there is none). Write it so it can be reused on other jobs: the question in a general form, the answer, and when it applies (for example "any question asking X"). Do not change other entries unless the candidate asks.
3. Show the saved answer bank lines in one short list. Then set "Status: APPROVED" and add "Answered: <YYYY-MM-DD HH:MM>". The Application routine applies it on its next run.
4. If the candidate says not to apply, set "Status: REJECTED" with the reason instead.
5. Skip or "later": leave it as QUESTIONS.

## Resumes (Status: PENDING)

For each resume, one at a time:
1. Show it. Copy the folder's resume PDF (the "Resume PDF file name" in config.md) into this conversation's artifacts folder as <Company>_<Role>.pdf, so the candidate can open it from the chat's files panel. Do not render images of it.
2. Below it, in a few lines: Company, Title, Match score, the job URL, the Fit summary and the Edits made from review.md.
3. Ask: "Approve, change, or reject?"

The candidate's answer:
- Approve: set "Status: APPROVED" and add "Approved: <YYYY-MM-DD HH:MM>". Go to the next resume.
- Reject: set "Status: REJECTED" and add "Rejected: <YYYY-MM-DD HH:MM> <reason, if given>". Go to the next resume.
- Change (any edit request):
  1. Append the request, word for word, under "Change requests" in review.md.
  2. Edit that folder's resume.tex. Write or reword bullets with the resume-bullet-writer skill (X-Y-Z structure, action verb, metric, scale) and follow the resume-writer skill rules and the AGENTS.md hard rules: never change company names, job titles, dates or education; every bullet must stay technically sound and defensible in an interview; keep the bullet counts and line patterns in "Resume structure" in config.md; no em or en dashes and none of the banned words. If a request would break a rule, say which rule and offer the closest change that keeps it.
  3. Rebuild and re-verify exactly as prompts/application_routine.md STEP 2 items 3 and 4 say: run `python tools/jh.py check-resume "applications/<folder>"` (it builds with pdflatex, deletes the build leftovers and checks every rule a program can) until it prints OK PASS, then do the checks no program can do. A change the candidate asked for that breaks a check: tell them which rule it breaks and ask before keeping it.
  4. Show the new PDF the same way (new file name, e.g. <Company>_<Role>_v2.pdf) and list what changed in one or two lines. Ask again. Keep "Status: PENDING" until the candidate approves or rejects.
- Skip or "later": leave it PENDING and go to the next one.
- "Approve all" (or similar): approve only when the candidate clearly says so; then approve every remaining PENDING resume without showing them.

## Rules
- Never apply to a job, open an application, or touch tracker.csv. The Application routine applies APPROVED jobs on its next scheduled run and closes REJECTED ones.
- Edit only review.md, resume.tex and the resume PDF in the job folder being reviewed (check-resume also writes check.json there), and answer_bank.md for answered questions.
- When finished, give a one-line tally: questions answered (jobs), resumes approved, changed then approved, rejected, still waiting.
