# Phone access (required setup)

Use JobHunt from your phone, privately, while the routines keep running on your computer. The dashboard on your phone lets you review resumes (approve, reject, request a change), answer queued questions, follow your pipeline and inbox, and chat with the Aside agent from its Aside page.

**This setup is required.** With resume review on, the routine writes a resume and then needs your decision, and unknown application questions wait for your answer. You will usually be away from the computer when that happens, so the dashboard on your phone is how the system reaches you. It takes about ten minutes, once. Do the parts below in order and stop when you can open the dashboard on your phone.

It stays private with [Tailscale](https://tailscale.com): your phone and computer join your own private network (a "tailnet"), and `tailscale serve` gives the dashboard an HTTPS address only your devices can open. Nothing is exposed to the internet.

```mermaid
flowchart LR
  phone["Your phone<br/>Tailscale app"]
  subgraph pc["Your computer"]
    ts["Tailscale serve<br/>https://your-pc.your-tailnet.ts.net:8443"]
    dash["JobHunt OS dashboard<br/>127.0.0.1:8765"]
    aside["Aside"]
  end
  phone -- "private tailnet (encrypted)" --> ts
  ts --> dash --> aside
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

1. Share it on your tailnet, on port 8443. Same command on Windows and macOS:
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

## 3. Aside chat on your phone

The dashboard's Aside page talks to the Aside app on your computer through its CLI, so no extra software is needed. Open it from the phone, start or continue a chat in your JobHunt project and say "review resumes". The agent follows prompts/resume_review.md: it shows each resume PDF, and you approve, ask for changes, or reject. It also asks you the queued application questions.

If you use more than one Aside profile, put the one the CLI should use on the first line of `os/aside_account.txt` (for example `u0:<profile-id>`). With no file the CLI picks its default.

## Troubleshooting

| Symptom | Fix |
|---|---|
| The `ts.net` address does not open on the phone | Turn Tailscale on in the phone app; check `tailscale status` lists both devices and both use the same account. |
| `tailscale serve` asks to enable HTTPS | Open the link it prints (or the admin console DNS page) and enable MagicDNS and HTTPS Certificates. |
| The page opens but says it cannot reach JobHunt OS | The dashboard is not running on the computer: start it, then reload. |
| Resume images do not show on the phone | Install poppler (`pdftoppm`); on Windows check the pdflatex path in profile/config.md. |
| The dashboard answers `{"error": "forbidden"}` | You opened it by the computer's Tailscale IP (100.x.x.x). Use the `https://...ts.net:8443` name from `tailscale serve status`. |
| The Aside page says Aside is not running | Open the Aside app on the computer, then refresh. |
| Nothing works after the computer slept | The computer must be awake with Tailscale running; the phone cannot wake it. |
| Stop all phone access | `tailscale serve --https=8443 off` (avoid `tailscale serve reset`, which also clears anything else you share). |
