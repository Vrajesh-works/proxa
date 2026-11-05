# Phone access with aside-relay (Windows)

Optional. With "Resume review before applying: Yes" in config.md, the application routine waits a few minutes per resume for your review (prompts/resume_review.md). [aside-relay](https://github.com/mym0404/aside-relay) lets you run that review chat from your phone: it is a small web app that talks to the Aside app on your PC, reached privately over Tailscale.

Upstream aside-relay targets macOS. `aside-relay-windows.patch` (next to this file) makes it run on Windows:
- ConPTY via pywinpty instead of the Unix pty/termios/fcntl modules (runner.py)
- `tasklist` instead of `pgrep` to check that Aside is running (server.py)
- no flashing console windows for child processes when run under pythonw (config.py)
- `ASIDE_ACCOUNT=u0:<profile-id>` support, to pin one Aside browser profile (config.py, daemon.py, runner.py)

## Requirements
- Aside app and Aside CLI installed and signed in, with the browser profile that holds your Jobright, Gmail and LinkedIn logins connected.
- Python 3.12+, Node.js 22+ and Git.
- Tailscale on the PC and on your phone, signed in to the same tailnet.

## Install
Run in PowerShell. `<relay>` is where you clone it, for example `$HOME\aside-relay`.

```powershell
git clone https://github.com/mym0404/aside-relay.git <relay>
cd <relay>
git checkout 648f66a          # the commit the patch was made against
git apply <JobHunt root>\docs\aside-relay-windows.patch
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pywinpty
npm ci
npm run build
```

If `git apply` fails on a newer upstream commit, stay on 648f66a or apply the hunks by hand (each is small).

## Configure
Create `~\.aside-relay\env` (the aside-relay README lists every key):

```
ASIDE_BIN=C:\Users\<you>\AppData\Local\Aside\CLI\current\aside.exe
ASIDE_ACCOUNT=u0:<profile-id>
```

`aside account` lists accounts and `aside host profiles` lists browser profile ids. Pin the connected profile with `u0:<profile-id>` when more than one is listed (for example an old disconnected one): plain `u0` can pick the wrong one.

Test in the foreground first: run `.venv\Scripts\python server.py`, open http://127.0.0.1:8799 (loopback logs in automatically) and send a message. On first start the relay creates its bridge token in `~\.aside-relay\token`. Copy it without printing it: `Get-Content $HOME\.aside-relay\token | Set-Clipboard`.

## Private HTTPS with Tailscale Serve
```powershell
tailscale serve --bg 8799
tailscale serve status         # shows https://<pc-name>.<tailnet>.ts.net (tailnet only)
```
Open that address on your phone, paste the bridge token under Settings > Access token once, and add it to the home screen. Use Serve, not Funnel, so it stays private to your tailnet.

## Start at login
Create a Task Scheduler task named "Aside Relay" with an "At log on" trigger:
- Program: `<relay>\.venv\Scripts\pythonw.exe`
- Arguments: `-c "import sys,runpy; f=open(r'<relay>\relay.log','a',buffering=1,encoding='utf-8'); sys.stdout=sys.stderr=f; sys.argv=['server.py']; runpy.run_path('server.py', run_name='__main__')"`
- Start in: `<relay>`

pythonw runs it without a console window; its output goes to relay.log.

## Use it
On your phone, open the relay, start a chat in your JobHunt project and say "review resumes". Claude follows prompts/resume_review.md: it shows each resume PDF, and you approve, ask for changes, or reject. The application routine applies approved jobs while it is still waiting, or on its next run. To drop a job without reviewing it, use Archive in the JobHunt OS dashboard.

## JobHunt OS dashboard on your phone
The same tailnet can serve the dashboard on a second port (the relay keeps 443):
```powershell
tailscale serve --bg --https=8443 http://127.0.0.1:8765
```
Open `https://<pc-name>.<tailnet>.ts.net:8443` on your phone and add it to the home screen. Applications > Needs you then works like on the PC: approve, reject or request changes (phones get an image of the resume; tap it for the PDF), and answer queued questions. It is tailnet only, like the relay; the dashboard has no login of its own, so never use Funnel for it. To stop serving it: `tailscale serve --https=8443 off`.
