# Set up Proxa in Aside

Proxa runs inside [Aside](https://aside.com), an AI browser for macOS and Windows. Aside is the only browser Proxa needs: its agent uses the job sites and inboxes you are already signed in to, reads and writes the Proxa folder on your computer, and runs the two routines on a schedule. Nothing else to install in the browser.

This guide takes about 30 minutes. Then the agent interviews you (SETUP.md) and creates your private files.

## What Aside provides

| Proxa needs | Aside feature |
|---|---|
| You signed in to job sites and email | Your Aside browser profile (imported from your old browser, or signed in once in Aside) |
| Logins for employer portals (Workday, Greenhouse, ...) | Aside Password Manager: the agent fills logins without seeing the passwords |
| Read and write the Proxa folder | A Project whose folder is the Proxa folder, plus Settings > Agents > File permissions |
| The resume-writer skill | Aside user skills |
| Hourly and every-3-hours runs | Routines (Settings > Routines) |
| "Resume ready for review" alerts | Aside notifications |

## 1. Install Aside

1. Download Aside from https://aside.com/download.
   - macOS 15.0 or later.
   - Windows 10 (version 22H2 or later) or Windows 11. Pick the x64 or ARM64 installer that matches your PC.
2. Open Aside and sign in, or create an account. The free plan allows 3 active routines; Proxa uses 2.
3. In onboarding, import your browsing data (history, cookies, bookmarks) from your current browser, so you start out signed in to your sites. From Safari, choose File > Export in Safari and upload the ZIP file.
4. Continue to Password Manager setup. Save your job site and email logins there.

## 2. Connect a model

Settings > Models > Providers > Connect. Either works:
- **Claude Subscription**: reuses your Claude Pro or Max plan.
- **Anthropic** API key.

Use your strongest Claude model for the Applications routine (it writes resumes and fills long forms) and a faster one for Inbox Sync. Proxa was built and tested with Claude Opus for applications and Claude Sonnet for inbox sync.

## 3. Sign in to your sites in Aside

Open each site in an Aside tab and sign in (tick "keep me signed in" where offered):
- Every job site you plan to use: Jobright, LinkedIn, Indeed, Glassdoor, Wellfound, Handshake, or others.
- The Gmail (or other) inbox you apply with. The routines read verification codes and job emails there.
- Any other inbox you want synced, such as a school Outlook account.

Employer portal accounts (Workday and similar) are created during runs; Password Manager keeps them. If a site signs you out later, the next run skips that site and says so in its summary. Sign in again in Aside and the following run picks it up.

## 4. Get Proxa and make it a Project

Clone the repo into your home folder:

```bash
# macOS (Terminal)
git clone https://github.com/Vrajesh-works/proxa.git ~/Proxa
```
```powershell
# Windows (PowerShell)
git clone https://github.com/Vrajesh-works/proxa.git $HOME\Proxa
```

On macOS keep it directly in your home folder, not in Documents, Desktop or Downloads: macOS asks for extra permission before background programs (like the dashboard at login) can read those folders.

In Aside:
1. Create a Project named **Proxa** and choose the cloned folder as its folder.
2. Open Settings > Agents > File permissions and add the Proxa folder with edit access.

## 5. Install the resume-writer and resume-bullet-writer skills

Aside loads your own skills from its user skills folder. Copy both skills there (resume-writer builds the resume, resume-bullet-writer structures every bullet):

```bash
# macOS
mkdir -p ~/.aside/u/0/skills/user
cp -R ~/Proxa/skills/resume-writer ~/Proxa/skills/resume-bullet-writer ~/Proxa/skills/critique ~/Proxa/skills/edit-resume ~/.aside/u/0/skills/user/
```
```powershell
# Windows
New-Item -ItemType Directory -Force "$HOME\.aside\u\0\skills\user" | Out-Null
Copy-Item -Recurse -Force "$HOME\Proxa\skills\resume-writer","$HOME\Proxa\skills\resume-bullet-writer","$HOME\Proxa\skills\critique","$HOME\Proxa\skills\edit-resume" "$HOME\.aside\u\0\skills\user\"
```

`u\0` (or `u/0`) is your first Aside account; if you use more than one, pick the folder of the account you run Proxa in. To check, start a new chat in the Proxa project and ask "Which skills do you have?": resume-writer and resume-bullet-writer should both be listed. Copy the skills again whenever `git pull` changes `skills/resume-writer` or `skills/resume-bullet-writer`.

## 6. Run the setup interview

Start a new chat in the Proxa project and send:

> Read SETUP.md and follow it.

The agent checks your tools (Python, LaTeX), asks which job sites to use and helps you set their search filters, reads your resume, and interviews you to create your private files (config, resume template, projects, answer bank). It ends with a test resume build and the dashboard. Plan for 45 to 60 minutes; you can stop and continue later in the same chat.

## 7. Create the two routines

Create them from the same Proxa project chat: ask the agent, for example

> Create two routines in this project. 1) "Proxa - Applications": prompt "Read <Proxa folder>/prompts/application_routine.md and follow it exactly.", every hour from 8 AM to 7 PM, Monday to Friday, Full access. 2) "Proxa - Inbox Sync": prompt "Read <Proxa folder>/prompts/inbox_sync_routine.md and follow it exactly.", every 3 hours from 8 AM to 11 PM, every day, Full access.

or create them yourself in Settings > Routines. Use these values (match the schedules in your config.md):

| Routine | Prompt | Schedule | Model | Permission |
|---|---|---|---|---|
| Proxa - Applications | `Read <Proxa folder>/prompts/application_routine.md and follow it exactly.` | Hourly, 8 AM to 7 PM, Mon to Fri (`0 8-19 * * 1-5`) | strongest Claude model | Full access |
| Proxa - Inbox Sync | `Read <Proxa folder>/prompts/inbox_sync_routine.md and follow it exactly.` | Every 3 hours, 8 AM to 11 PM, daily (`0 8-23/3 * * *`) | faster Claude model | Full access |

Good to know:
- **Short prompts that point to the files** mean a `git pull` updates the routines too. If you paste a whole prompt file into a routine instead, paste it again after every update.
- **Why Full access:** nobody watches a scheduled run. In Guard mode the agent asks before using any folder outside the approved ones (file uploads can go through a temporary folder), and a run waiting for approval stalls. If you prefer Guard, keep the Proxa folder under File permissions and watch the first runs.
- **Keep the chat.** A routine belongs to the chat that created it. Deleting that chat deletes its routines; archiving it pauses them until you unarchive it (Settings > Archived chats).
- **Create routines in the Aside app**, not with `aside exec` from a terminal: terminal sessions are temporary, and routines created there can disappear with them.
- **Keep the computer awake with Aside running** during the scheduled hours; the routines run on this computer. Aside skips a run that would overlap the previous one, and the routine itself also guards with `applications/run.lock`.
- **Allow notifications** for Aside in the operating system (macOS: System Settings > Notifications > Aside; Windows: Settings > System > Notifications), so you hear about resumes to review, questions, interviews and offers.

## 8. Watch the first run

In Settings > Routines, choose Run now on Proxa - Applications and follow it in its chat. Check that:
- each job site opens signed in, with your saved filters;
- a job folder appears in `applications/` with `resume.tex` and the PDF;
- with resume review on, the dashboard shows it on the Needs you page, under To review;
- after you approve it, the application is submitted and a row appears in `tracker.csv`.

## 9. Daily use

- **Dashboard:** http://127.0.0.1:8765 (`Proxa.bat` on Windows, `Proxa.command` on macOS). Review resumes (approve, reject, request a change), answer queued questions, follow your pipeline and inbox.
- **Chat:** in the Proxa project say "review resumes" to review and answer questions in a conversation (prompts/resume_review.md).
- **Phone (required):** the dashboard on your phone, privately over Tailscale on Windows or macOS, is where you review resumes and answer questions while you are away: [phone-access.md](phone-access.md). Set it up before the first run.

## Updating

```bash
cd ~/Proxa && git pull        # Windows: cd $HOME\Proxa; git pull
```
Your private files are untouched. Copy `skills/resume-writer` into Aside again if it changed (step 5). Routines that point to the prompt files need nothing else. After a change to `os/server.py`, restart the dashboard.

## Troubleshooting

| Symptom | Fix |
|---|---|
| A run says a job site was signed out | Open the site in Aside, sign in, save the login in Password Manager. |
| A run sits waiting for approval | Set the routine's permission to Full access, or add the folder it asked about under File permissions. |
| A routine vanished | Its chat was deleted. Create it again from a chat you keep. |
| A routine stopped running | Its chat is archived: Settings > Archived chats > Unarchive. Or it is paused in Settings > Routines. |
| "pdflatex not found" | Fix the `pdflatex` path in profile/config.md (step 1 of SETUP.md lists the usual paths). |
| Resume runs over one page | `python tools/jh.py check-resume "applications/<folder>"` lists every broken rule; the routine fixes and retries up to 3 times, then logs FAILED CHECK. The dashboard's Activity > Health tab shows the most common problems. |
| A run stopped with BUSY, TAKEN or REFUSED | That is a tools/jh.py gate doing its job (another run is active, the job was already handled, or the job is not approved or already applied). Activity > Health lists each refusal and why. |
| No alerts | Allow Aside notifications in the operating system settings. |
| Dashboard does not open | Run `python os/server.py` (Windows) or `python3 os/server.py` (macOS) in the Proxa folder and read the error. |
