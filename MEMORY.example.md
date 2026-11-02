# JobHunt Memory

Read at the start of every run. Keep it short.
Template: SETUP.md copies this to MEMORY.md (private, gitignored). The routines append to MEMORY.md.

## Known form issues
- Similar school names in dropdowns (e.g. two universities with the same name in different countries). Check city and state before picking.
- Wrong state / county.
- Wrong dates or locations on education/experience.
- Unfinished degree set as highest degree obtained.
- Years of experience = 0.
- SMS opt-in defaults to Yes. Set No / Opt-Out.
- Lever resume parse autofills "Current company" with the most recent employer. Clear it if not currently employed.

## Tips
- Locked template with ragged2e justify can run a few lines over one page at default list spacing. \setlist[itemize,2]{itemsep=1pt} after the ragged2e line usually fits it (2pt can overflow). Also keep 1-line bullets to one line.
- Browser/REPL file uploads may only work from the session tmp folder: copy the resume PDF there first.

## Run history
<!-- One line per run: time | applied | liked-manual | today's total | open issues -->
