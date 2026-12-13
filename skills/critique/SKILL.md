---
description: "Critique a tailored resume (resume.tex) against its job description for the Proxa routine: 8-part score, AI scan, ranked fixes. Writes critique.md in the job folder."
user-invocable: true
---

# /critique

**User input:** `$ARGUMENTS`

`$ARGUMENTS` is the job folder, for example `applications/2026-12-03_Acme_Software-Engineer`. It holds jd.txt, research.md and resume.tex (written by the resume-writer skill). This skill only reads and scores; it never edits resume.tex (that is /edit-resume's job) and it never applies, sends email or opens a job site.

Where it sits in the routine: Job description -> resume-writer -> resume.tex -> **/critique** -> /edit-resume -> candidate review -> apply.

It runs without the candidate: never stop to ask or wait. If the candidate types feedback while it runs in a chat, take it into account and continue.

---

## Safety rules

**Accuracy > Relevance > Impact > ATS > Brevity**

- Every claim must be backed by the resume sources: profile/resume_template.tex, profile/company-projects.md, profile/resume-bullet-library.md, profile/projects.md (and profile/answer_bank.md for personal facts). A number, tool, language or outcome that is in none of them is a Tier 1 fix (remove or replace it).
- The hard rules in AGENTS.md and "Resume rules specific to me", "Resume structure" and "Resume checks" in profile/config.md are law. Do not score them down as taste and do not suggest anything that breaks them (one backend language per company, entry-level scope only, one Agile bullet, skills line rules, bullet counts and line patterns, bold limits, opening-word limit, no em or en dashes, banned words).
- Locked content: company names, titles (except the Kurm Infotech "Intern" title rule), dates, education and contact details come from resume_template.tex. Never flag them for editing. Flag a different email than the one in config.md.
- Never suggest a cover letter (cover letters are skipped in this system).

---

## Protocol

1. Read AGENTS.md, profile/config.md, the folder's jd.txt, research.md and resume.tex, and the resume sources above.
2. Mechanical check: run `python tools/jh.py check-resume "<job folder>"` (it builds the PDF named by "Resume PDF file name" in config.md, then checks structure, dashes, banned words, page count and metadata). Record its result and every problem it lists as Tier 1 fixes. Use the built PDF to look at page fill and header wrapping (pdftotext -layout is fine).
3. Run the critique below. **The output MUST contain all 8 sections.**

   1. **Domain lens**: reviewer persona (who reads this resume at this company), what the company builds, JD vocabulary (must-have vs nice-to-have technical keywords), gaps ranked fatal / serious / cosmetic, and whether the candidate's real experience transfers.
   2. **Five-perspective read**: ATS parser, recruiter (10 seconds), HR (30 seconds), hiring manager (2 minutes), engineer (10 minutes). One verdict line each.
   3. **Eight-part score (100 points)**, table with score, max and one-line reason:
      ATS keyword match 20, Technical skills section 10, Experience bullets 30, Projects 15, Narrative and role fit 10, Format and visual 5, Credibility and interview defensibility 10. (Eight parts: these seven plus part 8, AI scan, shown separately as pass or fail and subtracted up to 10 points if it fails. Total is out of 100.)
   4. **Interview likelihood**: low / medium / high per reader, and what caps the score.
   5. **Tiered fixes**: Tier 1 (worth 1 point or more, or a rule or accuracy violation), Tier 2 (0.3 to 0.9), Tier 3 (under 0.3). Each fix names the exact line, the exact replacement text, and the source file the new content comes from.
   6. **Interview bridge points**: 5 to 7 things from the resume the candidate should be ready to explain in an interview.
   7. **Standalone assessment**: with no cover letter, does the resume earn an interview by itself? One paragraph plus the single biggest weakness.
   8. **AI scan and final verification**: AI fingerprint scan of the text (banned words from AGENTS.md; stock phrases such as "passionate", "proven track record", "results-driven", "cutting-edge", "dynamic"; repeated sentence shapes; every bullet starting alike; vague claims with no tool or outcome; numbers that look invented), then the checklist: check-resume result, bullets traceable to sources, every bullet defensible in an interview, bold keyword count 15 to 25 and none repeated more than twice, opening words used at most 3 times, skills lines at least 3 items each.

4. Save everything to `<job folder>/critique.md`. Start it with a line `Score: NN/100` and a line `Tier 1 fixes: N`. If a critique.md already exists, keep its old score as `Previous score: NN/100`.
5. Reply with one block: the score, the Tier 1 and Tier 2 fix list (short), and the interview likelihood. Do not wait for an answer.

Write plainly: no em dashes or en dashes, none of the banned words in AGENTS.md.