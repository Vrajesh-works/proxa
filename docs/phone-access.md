# Phone access (optional)

Use JobHunt from your phone, privately, while the routines keep running on your computer:

- **Dashboard on your phone:** review resumes (approve, reject, request a change), answer queued questions, and follow your pipeline and inbox. Most people only need this part.
- **Review chat on your phone** (extra): talk to the Aside agent from your phone, for example "review resumes", through [aside-relay](https://github.com/mym0404/aside-relay).

Both stay private with [Tailscale](https://tailscale.com): your phone and computer join your own private network (a "tailnet"), and `tailscale serve` gives each page an HTTPS address only your devices can open. Nothing is exposed to the internet.

```mermaid
flowchart LR
  phone["Your phone<br/>Tailscale app"]
  subgraph pc["Your computer"]
    ts["Tailscale serve<br/>https://your-pc.your-tailnet.ts.net"]
    dash["JobHunt OS dashboard<br/>127.0.0.1:8765"]
    relay["aside-relay (optional)<br/>127.0.0.1:8799"]
    aside["Aside"]
  end
  phone -- "private tailnet (encrypted)" --> ts
  ts -- ":8443" --> dash
  ts -- ":443" --> relay --> aside
```

## 1. Install Tailscale

1. On your computer, install Tailscale from https://tailscale.com/download (Windows installer; on macOS the Mac App Store or standalone app) and sign in.
2. On your phone, install the Tailscale app (App Store on iPhone, Google Play on Android) and sign in with the **same account**. Turn the connection on.
3. In the Tailscale admin console (https://login.tailscale.com/admin/dns), make sure **MagicDNS** and **HTTPS Certificates** are enabled. `tailscale serve` needs them for its `https://...ts.net` addresses; if they are off, the first `tailscale serve` command prints a link to enable them.
4. Check from a terminal on the computer:
   ```bash
   tailscale status
   ```
   It should list both your computer and your phone.

**macOS:** if Terminal says `tailscale: command not found`, use the full path of the CLI inside the app, for example:
```bash
alias tailscale=/Applications/Tailscale.app/Contents/MacOS/Tailscale
```
(add that line to `~/.zshrc` to keep it).

## 2. Dashboard on your phone

The dashboard must be running on the computer (`JobHunt OS.bat` on Windows, `JobHunt OS.command` on macOS, or started at login as SETUP.md step 12 describes).

1. Share it on your tailnet, on port 8443 (this leaves 443 free for the review chat). Same command on Windows and macOS:
   ```bash
   tailscale serve --bg --https=8443 http://127.0.0.1:8765
   tailscale serve status
   ```
   `serve status` prints the address, like `https://your-pc.your-tailnet.ts.net:8443`. `--bg` keeps it running in the background, also after restarts.
2. On your phone, with Tailscale on, open that address (include `:8443`).
3. Add it to your home screen so it opens like an app:
   - **iPhone (Safari):** Share > Add to Home Screen.
   - **Android (Chrome):** menu (three dots) > Add to Home screen, or Install app.

Applications > Needs you then works like on the computer. Phones get an image of each resume (tap it for the PDF); the image needs `pdftoppm` on the computer (included with MiKTeX on Windows; `brew install poppler` on macOS).

To stop sharing the dashboard:
```bash
tailscale serve --https=8443 off
```

> **Never use Funnel** (`tailscale funnel`) for the dashboard. Funnel puts a page on the public internet, and the dashboard has no login of its own. Serve keeps it inside your tailnet. The dashboard also only answers to `127.0.0.1`, `localhost` and your `*.ts.net` name.

## 3. Review chat on your phone (optional)

[aside-relay](https://github.com/mym0404/aside-relay) is a small web app that lets your phone chat with the Aside app on your computer. Use it if you want to review resumes or answer questions in a conversation instead of the dashboard.

### macOS

aside-relay is built for macOS, so it runs as is. Requirements: Python 3.11+, Node.js 22 or newer, Git, and the Aside CLI signed in to the same account as the Aside app (`brew install python@3.13 node@24`).

```bash
# Check that Aside and its CLI are ready
open -a Aside
~/.local/bin/aside account list

# Install
mkdir -p ~/projects && cd ~/projects
git clone https://github.com/mym0404/aside-relay.git
cd aside-relay
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci && npm run build

# Configure (writes ~/.aside-relay/env), then try it at http://127.0.0.1:8799
.venv/bin/python scripts/setup.py --yes
.venv/bin/python server.py          # Ctrl-C to stop once it works

# Start it at login (launchd)
.venv/bin/python scripts/setup.py --install-service

# Share it on your tailnet (port 443) and copy the access token
tailscale serve --bg --https=443 http://127.0.0.1:8799
tailscale serve status
pbcopy < ~/.aside-relay/token
```

On your phone, open the `https://...ts.net` address from `serve status`, go to Settings > Access token, paste the token, and press Connect. Then add it to your home screen as in section 2. The aside-relay README has every option and troubleshooting step.

### Windows

Upstream aside-relay targets macOS; a small patch in this repo makes it run on Windows. Follow [aside-relay-windows.md](aside-relay-windows.md): install with the patch, configure, share it with `tailscale serve --bg 8799`, and start it at login with Task Scheduler.

### Use it

In the relay, start a chat in your JobHunt project and say "review resumes". The agent follows prompts/resume_review.md: it shows each resume PDF, and you approve, ask for changes, or reject. It also asks you the queued application questions.

## Troubleshooting

| Symptom | Fix |
|---|---|
| The `ts.net` address does not open on the phone | Turn Tailscale on in the phone app; check `tailscale status` lists both devices and both use the same account. |
| `tailscale serve` asks to enable HTTPS | Open the link it prints (or the admin console DNS page) and enable MagicDNS and HTTPS Certificates. |
| The page opens but says it cannot reach JobHunt OS | The dashboard is not running on the computer: start it, then reload. |
| Resume images do not show on the phone | Install poppler (`pdftoppm`); on Windows check the pdflatex path in profile/config.md. |
| The dashboard answers `{"error": "forbidden"}` | You opened it by the computer's Tailscale IP (100.x.x.x). Use the `https://...ts.net:8443` name from `tailscale serve status`. |
| The address shows the review chat instead of the dashboard | You left out `:8443`; the plain address (port 443) is the relay. |
| Nothing works after the computer slept | The computer must be awake with Tailscale running; the phone cannot wake it. |
| Stop all phone access | `tailscale serve --https=8443 off` and `tailscale serve --https=443 off` (avoid `tailscale serve reset`, which also clears anything else you share). |
