---
description: "Refine a tailored resume (resume.tex) in a Proxa job folder using critique.md. Applies the fixes within the candidate's rules, rebuilds, and checks it. Last step before the candidate's review."
user-invocable: true
---

# /edit-resume

**User input:** `$ARGUMENTS`

`$ARGUMENTS` is the job folder (for example `applications/2026-12-03_Acme_Software-Engineer`) and optionally quoted extra instructions. The folder holds jd.txt, research.md, resume.tex and critique.md (written by /critique). Only edit files inside that folder. Never apply, send email or open a job site.

Where it sits in the routine: Job description -> resume-writer -> resume.tex -> /critique -> **/edit-resume** -> candidate review -> apply.

It runs without the candidate: never stop to ask or wait for confirmation. Decide, apply, verify. If the candidate gives instructions in the arguments or in a chat, they come first.

---

## Safety rules (always)

**Accuracy > Relevance > Impact > ATS > Brevity**

- Every bullet, number, tool and skill must come from the resume sources: profile/resume_template.tex, profile/company-projects.md, profile/resume-bullet-library.md, profile/projects.md. Never invent anything. If a critique fix needs content the sources do not have, skip that fix and say so in the edit log.
- The hard rules in AGENTS.md and "Resume rules specific to me", "Resume structure" and "Resume checks" in profile/config.md still apply to every edit: one backend language per company, entry-level scope only, one Agile bullet, skills line rules, locked bullet counts and line patterns, 1-line bullets fill the line, bold limits (15 to 25 bolded items, a keyword at most twice), an opening word at most 3 times, no testing bullets in Projects, no em or en dashes, none of the banned words, every project heading with its own name, stack and GitHub link.
- Locked content: company names, dates, education and contact details from resume_template.tex, and the job titles (only the Kurm Infotech title may change, and it must end with "Intern"). If a critique item asks to change locked content, refuse it and log it as `[LOCKED - not changed]`.
- Use the email from config.md.
- Never create or edit the PDF any other way than check-resume.

---

## Steps

1. Read AGENTS.md, profile/config.md, the resume sources, and the folder's jd.txt, research.md, resume.tex and critique.md. Extra instructions in `$ARGUMENTS` rank first, then critique Tier 1 fixes, then Tier 2. Tier 3 only if it costs nothing. Ignore a fix that conflicts with a rule above.
2. For each fix, classify it: MODIFY (change the text of a bullet or skills line), SWAP (replace a bullet with a better sourced one of the same line length), REMOVE or ADD only if the locked bullet counts stay the same, or LOCKED (refused). Keep the line pattern for every bullet.
3. Edit resume.tex, one section at a time.
4. Run `python tools/jh.py check-resume "<job folder>"`. On FAIL fix every listed problem and run it again. At most 3 runs in total for this step. It must end with OK PASS before you reply.
5. Re-check what no program can: each edited bullet is technically sound and defensible in an interview, has a strong verb and a specific outcome, and the bold keyword count is still 15 to 25.
6. Write `<job folder>/edit_log.md`: the critique score you started from, each applied change (what, why, which critique item, which source file), each skipped or LOCKED item with the reason, and the final check-resume result. The critique is now out of date: add the line `Critique: STALE after edits` at the top of critique.md. Do not run /critique again.
7. Reply with one block: PASS or FAILED CHECK (with the remaining problems), number of changes applied and skipped, and anything the candidate should look at in review. Do not wait for an answer. The main agent writes review.md afterwards.

Write plainly: no em dashes or en dashes, none of the banned words in AGENTS.md.