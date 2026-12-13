---
name: "resume-writer"
description: "The candidate's resume building prompt system. Use for every job application, running Prompt 1 (company and job research), Prompt 2 (fill the LaTeX resume template) and Prompt 3 (ATS score and final review) in order."
---

<!-- The candidate's prompt system. Do not edit its wording without asking the candidate first. "I" and "my" mean the candidate in profile\config.md. All paths are relative to the Proxa root.
     Terms used below, all from "Resume structure" in profile\config.md: PRIMARY ROLE = the company marked primary; SUPPORT ROLE = the company marked support; locked bullet counts = the Bullets column plus the project bullets; locked line lengths = the Line pattern column. Also apply "Resume rules specific to me" in config.md. -->

# Resume Building Prompt System

Use these prompts IN ORDER every time you apply for a job

## PROMPT 1 - COMPANY AND JOB RESEARCH

(Send this first, before anything else)

I am applying for this job. Before you touch my resume, I need you to do deep research on this role and company. Do the following steps in order and show me the output of each step clearly.

### STEP 1 - RESEARCH THE COMPANY

Search the web for:
- What does this company actually do (their specific team for that role) and what is their core product
- What is their current tech stack (engineering blog, job postings, LinkedIn, GitHub) by that particular team
- What software, data or cloud problems are they solving right now
- What cloud platform, software tools, ai tools and other tech they use

### STEP 2 - RESEARCH THE ROLE

Read the job description carefully and extract:
- The 5 most important technical skills they are looking for (rank them 1 to 5)
- The 5 most important responsibilities of this role (rank them 1 to 5)
- Any specific tools, platforms, or frameworks mentioned more than once
- The single most repeated technical keyword - this is the most critical ATS term
- Seniority level and what that tells us about what they expect day to day

### STEP 3 - HIGHLIGHT ONLY TECHNICAL KEYWORDS

From the job description, list only the technical keywords - tools, platforms, languages, frameworks, methodologies. Ignore all soft skills. Bold every keyword that also appears in my resume data so I know what I already have covered.

### STEP 4 - GAP ANALYSIS

Compare the job requirements against my resume bullet library (profile\resume-bullet-library.md) and tell me:
- Which of their top requirements I have strong evidence for
- Which I have partial evidence for
- Which I do not have direct evidence for but could be framed from adjacent experience at any of my companies (profile\resume_template.tex)
- Suggest how to frame any gap naturally without fabricating work I never did

When the research is done, continue straight to Prompt 2 and then Prompt 3, in order, to create the full resume.

## PROMPT 2 - FILL THE RESUME

(Send this after Prompt 1 is done)

Now fill my blank LaTeX template (profile\resume_template.tex) using the research above and my resume bullet library (profile\resume-bullet-library.md). Follow every rule below exactly.

### RULES FOR TECHNICAL SKILLS SECTION

- Keep exactly 4 lines (Languages, Frameworks, Cloud & DevOps, Databases & Testing), one heading per line, all skills on that same line - no wrapping to a second line. There is no Tools line; never add one
- Reorder skills within each line so the most JD-relevant ones appear first
- You may swap out less relevant skills to make room for JD keywords
- You can add any skill that is relevant to the job description even if I have never used it - the goal is to get my resume picked, but only real technologies (languages, frameworks, libraries, cloud services, databases, tools)
- No concepts or methodologies in the Technical Skills section (set 2026-11-05): never list things like "AI-enabled development", "AI/ML concepts", "Agile/Scrum", "SDLC", "CI/CD practices", "OOP", "Microservices architecture" as skills or tools. This section shows my actual skills; it is not a keyword dump for every term the JD asks for. JD concepts belong naturally in experience bullets, not in the skills lines
- The most repeated JD technical keyword must appear in the skills section
- AT LEAST 3 SKILLS ON EVERY LINE and a natural list (set 2026-11-22, overrides any older rule that says otherwise): every line (Languages, Frameworks, Cloud & DevOps, Databases & Testing) has at least 3 items. Do not copy only the JD skills: also add the skills normally required for the role even if the JD does not name them, from my resume sources. Languages: at least 3 (main language + SQL + JavaScript/TypeScript, etc.). Frameworks: at least 3, with React as the default front-end framework plus the job's API/backend frameworks. Cloud & DevOps: always AWS, Git, GitHub plus Docker/CI-CD tools that fit. Databases & Testing: at least 2 databases (e.g. PostgreSQL, MySQL) and at least 1 testing tool. Never list a tool with no basis in the resume sources.

### RULES FOR OTHER EXPERIENCES

- Never Use Projects/data name used in JD. where sometimes it says you will be working on this projects.
- Use my company projects file (profile\company-projects.md) for this: choose 1-2 project that fit the JD and based on it make experience. So it will be company wise projects. Use my resume bullet library (profile\resume-bullet-library.md) for extra wording.

### RULES FOR PRIMARY ROLE EXPERIENCE (most important - they read this first)

- This is my current and most recent role - it must directly mirror what this job is asking for
- Pick the PRIMARY ROLE project from profile\company-projects.md, following any project rule in "Resume rules specific to me" in config.md
- Keep all PRIMARY ROLE bullets on one consistent tech stack. Never mix different main languages in this one role (for example Java in some bullets and Python in others)
- "The job title for the PRIMARY ROLE can be changed to match the JD, but never use a title higher than the level I can justify - if the JD asks for a Lead or Senior role, use the base title (e.g. 'Lead Software Engineer' to 'Software Engineer', similar for other roles, don’t tell that I was in senior role)
- The first 2-3 bullets must use the exact technical keywords from the JD naturally in context
- If the JD asks for Java Springboot React - Java Springboot React work must be in bullet 1 or 2
- If the JD asks for AWS - AWS must appear in bullet 1 or 2
- If the JD asks for AI, Database, Testing, or any specific tool - surface those naturally showing I have used it at the PRIMARY ROLE in a way that is realistic and justifiable in an interview
- Every bullet must describe work that is genuinely possible and realistic at an enterprise software engineering role
- The most critical JD keyword must appear at least twice across the PRIMARY ROLE bullets
- You may rephrase bullets to use JD language as long as the points make proper sense and are justifiable in an interview
- You can put any point even if I have not done that exact work - it just needs to make proper sense, be technically accurate, and be something I could defend in an interview given my background
- Bold the keywords and other skills as well, but never bold the same keyword more than 2 times on the whole resume (see Formatting rules).

### RULES FOR OTHER EXPERIENCES

- SUPPORT ROLE bullets should support and reinforce the PRIMARY ROLE story
- Rotate in the most JD-relevant bullets from the resume bullet library for each role
- SUPPORT ROLE bullets should show depth and scale (see its Treatment in config.md)
- The second most critical JD keyword should appear at least once in the PRIMARY ROLE or SUPPORT ROLE
- You can change any numbers or percentages if you think it will suit better for that job role, as long as the figure is still realistic
- You can put any point across all experiences that makes sense for the job, is technically sound, and is something I could justify in an interview
- Exactly 1 Agile bullet on the whole resume: a 1-line bullet in the PRIMARY ROLE (its last 1-line slot), written at entry level, e.g. "Worked on assigned Jira tickets in two-week Agile sprints and joined daily standups, code reviews and retrospectives". Never claim product owner or lead work anywhere (planning sprints, estimating stories, creating or writing tickets or user stories, splitting epics, managing a backlog, writing requirements, specs or acceptance criteria, training users). No Agile bullet in the SUPPORT ROLE or other roles.
- Kurm: ONE project per resume. Pick the single Kurm Infotech project (company-projects.md) that best fits the JD and write all 4 Kurm bullets about it, in the JD's main backend language when it fits. Do not default to the Stripe/PayPal eLearning + SQL reports bullets.
- Never write "99.9%" uptime/reliability in any bullet (looks vague/fake), even if a source lists it.
- One backend language per company: each experience uses ONE main backend language/stack (Java, Python, C#/.NET, Node.js, Go...). Never mix two backend languages inside one company. JavaScript/TypeScript as that role's front end and SQL are fine. Skills "Languages" lists only languages used in the bullets.

### RULES FOR PROJECTS

- Use projects from my projects.md file (profile\projects.md), use only the most relevant ones, as many as "Projects on resume" in config.md

### RULES FOR FORMATTING (STRICT - DO NOT BREAK THESE)

LOCATION RULE (apply this before filling the resume):
- Check the job description for the job location (city, state)
- If the job is in a specific city, change my "Home location" (config.md) in the heading to that city
- If the job is remote, keep my home location
- If the job does not specify a location, keep my home location
- Example: job in New York - set heading to "New York, NY"
- Example: job in San Francisco - set heading to "San Francisco, CA"
- Example: job in Seattle - set heading to "Seattle, WA"
- Remove "Open to Relocate" from the heading entirely - just put the city and state
- The rest of the heading line stays exactly the same - only swap the city

- File name: every resume PDF is named by "Resume PDF file name" in config.md (compile with -jobname set to that name without .pdf). Never use another name
- Fill ONLY the \resumeItem{} placeholders in the blank template
- Do not add or remove any bullets - bullet counts are locked ("Resume structure" in config.md)
- Bullet line lengths are locked too: a placeholder marked "% 2-line bullet" (it holds \mbox{}\\\mbox{}) must become one bullet that fills exactly 2 full lines; an empty \resumeItem{} must fit on exactly 1 line. Replace the \mbox{}\\\mbox{} filler with the bullet text (no manual line breaks)
- Do not change any date, company name, or education line
- "You may change the job title at any experience to best match the JD, but strip any seniority prefix (Lead, Senior, Principal, Staff) that I cannot justify - always use the base role title"
- Do not use any special LaTeX symbols - no \textasciitilde, no \rightarrow, no $...$ math mode, no -- or ---
- Use only simple hyphen ( - ) as separator, never en-dash or em-dash
- Every bullet must use justified text inside \begin{justify}...\end{justify}
- Bold using \textbf{}: all numbers, percentages, dollar amounts, and every technical keyword from the JD
- MORE HIGHLIGHTED KEYWORDS (set 2026-11-22, senior engineers said too few keywords were bold): every bullet carries 1 or 2 bold important JD keywords (3 only in a rare strongest bullet): technologies, platforms, frameworks, protocols, domain terms the JD stresses, plus a few numbers. SWEET SPOT: 18 to 24 bolded items on the whole resume (never above 25, never below 15), no bullet without at least 1. Headings, titles and skills labels do not count. Never bold filler words. Spread DIFFERENT keywords across bullets so the Bold limit below is still respected.
- Bold limit (set 2026-11-05): the same keyword may be bolded at most 2 times across the whole resume (experience and project bullets combined; the Technical Skills section does not count). Later uses of that keyword stay plain text. Bolding the same word over and over looks spammy.
- Keep each skill line to strictly one line - trim content if a line would wrap
- Anyskill not mentioned in the resume it means i have made the project of that particular skill but have not added in resume. It is added in cover letter so nothing it fake

OUTPUT: Give me only the complete filled .tex file ready to compile in Overleaf. No explanation needed.

## PROMPT 3 - ATS SCORE AND FINAL REVIEW

(Send this after you receive the filled .tex from Prompt 2)

Before I compile this resume, run a full ATS and quality check and fix everything that fails.

### CHECK 1 - ATS KEYWORD SCORE

- List the top 15 technical keywords from the job description
- Check how many appear naturally in the resume
- Calculate the match percentage
- If the score is below 80%, identify which keywords are missing and add them naturally into the most relevant existing bullets
- Recheck and confirm the final score is 90% or above before giving me the output

### CHECK 2 - KEYWORD DENSITY

- The single most important JD keyword must appear at least 2-3 times across the full resume
- The second most important keyword must appear at least 2 times
- If either falls short, adjust the relevant bullets to include them naturally

### CHECK 3 - INTERVIEW DEFENSIBILITY CHECK

Read every bullet and flag anything that:
- Is technically inaccurate or impossible to have done at an enterprise software engineering role
- Cannot be explained or defended in a technical interview by someone with my background
- Sounds like it was written by AI - flag any use of words like spearheaded, leveraged, utilized, synergized, robust, seamless, cutting-edge, or transformative and replace with plain direct language

### CHECK 4 - FORMATTING CHECK

- Does any skill line wrap to a second line? If yes, trim it immediately
- Are all special characters removed? No math symbols, no long dashes, no arrows
- Are bullet counts correct - matching "Resume structure" in config.md?
- Is any keyword bolded more than 2 times across the bullets? If so, un-bold the extra uses.
- Does every bullet have 1 or 2 bold JD keywords and does the resume have 18 to 24 bolded items (never above 25)?
- Does every Technical Skills line have at least 3 items (React as default front-end framework, AWS/Git/GitHub in Cloud & DevOps, at least 2 databases and 1 testing tool)?
- Does the Technical Skills section list only real technologies, with no concepts or methodologies (AI-enabled development, AI/ML concepts, Agile/Scrum, SDLC)?
- Is there exactly 1 Agile bullet, 1 line, in the PRIMARY ROLE, written at entry level (no planning sprints, estimating stories, writing tickets/requirements/acceptance criteria)?
- Does each company section use only ONE backend language (plus JS/TS front end and SQL)?
- Does every bullet match its locked line length - 2-line bullets fill 2 full lines, 1-line bullets fit on 1 line?
- Does the resume compile to one page?

OUTPUT: Give me only the final corrected complete .tex file ready to compile. No explanation needed.

## QUICK REFERENCE - WHAT CLAUDE MUST NEVER DO

- Change any company name, date, or education entry
- Use em-dash, en-dash, arrows, or any LaTeX math symbols in visible text
- Add or remove bullets from the locked counts, or change a bullet's locked line length
- Use words like spearheaded, leveraged, utilized, synergized, robust, seamless
- Let any skill line wrap to a second line
- Produce more than one page
- Copy text directly from a project readme - always rewrite in first person
- Write a bullet that is technically impossible or indefensible in an interview


