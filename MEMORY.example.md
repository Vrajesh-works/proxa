# JobHunt Memory

Read at the start of every run. Keep it short: only tips every run needs.
Template: SETUP.md copies this to MEMORY.md (private, gitignored). The routines add tips here.

## Where memory lives
- memory/sites/<site>.md: known form issues for one job site or application system (workday.md, icims.md, greenhouse.md ...) and general.md for every form. The main agent does not read them. Each apply subagent reads general.md and the file for the form it fills. Add a new form issue at the bottom of that site's file (create the file if missing, same header style), never here.
- runs.jsonl: the run log, written only by tools/jh.py (run start, claims, resume checks, applications, refusals, notes). The dashboard Runs and Health tabs show it. Add a run note with `python tools/jh.py note "..."`.

## Tips
- Locked template with ragged2e justify can run a few lines over one page at default list spacing. \setlist[itemize,2]{itemsep=1pt} after the ragged2e line usually fits it (2pt can overflow). Also keep 1-line bullets to one line. `python tools/jh.py check-resume "<job folder>"` shows which bullets wrap.
- Browser/REPL file uploads may only work from the session tmp folder: copy the resume PDF there first.

<!--
Example for memory/sites/general.md (SETUP.md creates it from this):

# General form notes

Read before filling ANY application form, together with the file for that form's job site in this folder. Add new notes at the bottom.

- Similar school names in dropdowns (e.g. two universities with the same name in different countries). Check city and state before picking.
- Wrong state / county.
- Wrong dates or locations on education/experience.
- Unfinished degree set as highest degree obtained.
- Years of experience = 0.
- SMS opt-in defaults to Yes. Set No / Opt-Out.
- Lever resume parse autofills "Current company" with the most recent employer. Clear it if not currently employed.
-->
