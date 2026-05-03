# Overleaf Session Management

The agent authenticates with Overleaf by saving browser cookies to a file called
`overleaf_session.json`. This file is the only thing that ties the agent to an
Overleaf account. Without it, every request triggers a fresh login — which almost
always hits a reCAPTCHA and fails in a headless environment.

---

## How the session works

1. On the first request (or after the session expires), the agent opens a
   Chromium browser and logs in using `OVERLEAF_EMAIL` and `OVERLEAF_PASSWORD`
   from the environment.
2. After a successful login the browser's full storage state (cookies + localStorage)
   is written to `overleaf_session.json`.
3. All subsequent requests load this file and inject the cookies directly — no
   login page is ever visited again.
4. Every 3 days the agent validates the session via an HTTP probe to
   `overleaf.com/project`. If the session is still alive the file's mtime is
   reset (another 3 days). If it's dead the file is deleted and the next request
   triggers a fresh login.

**Session file location**

| Environment | Path |
|---|---|
| Local (outside Docker) | `agents/overleaf-agent/data/overleaf_session.json` |
| Docker (local dev) | Named volume `overleaf_agent_data`, mounted at `/app/data/` |
| Docker (server) | Same named volume, persists across container restarts |

---

## Local development

### First-time setup

Run the session seeder **once** on your local machine. It opens a real Chromium
window so you can solve the reCAPTCHA manually:

```bash
cd agents/overleaf-agent
bash setup-session-docker.sh
```

This reads `OVERLEAF_EMAIL` and `OVERLEAF_PASSWORD` from the root `.env` file,
pre-fills them, and waits for you to solve the CAPTCHA and click Log in.
The session is saved to `agents/overleaf-agent/data/overleaf_session.json`.

### Running locally (without Docker)

```bash
cd agents/overleaf-agent
python setup_session.py      # opens browser — solve CAPTCHA once
uvicorn main:app --port 8001
```

### Running with Docker Compose

```bash
# First time — copy local session into the named volume
docker compose up overleaf-agent -d
docker cp agents/overleaf-agent/data/overleaf_session.json \
    lpm-overleaf-agent:/app/data/overleaf_session.json

# Subsequent starts — session is already in the volume
docker compose up overleaf-agent -d
```

> **Why copy instead of using the bind mount?**
> `docker-compose.yml` mounts a **named volume** (`overleaf_agent_data`) for the
> agent's data directory. Named volumes are not tied to a local path, so the
> session file survives image rebuilds and redeployments. The one-time `docker cp`
> seeds the volume.

---

## Deploying to a server

### Step 1 — Seed the session on your local machine

Do this before touching the server. Overleaf's reCAPTCHA requires an interactive
browser, which a headless server cannot provide.

```bash
bash agents/overleaf-agent/setup-session-docker.sh
# Solve the CAPTCHA in the browser that opens, then close it.
```

The session is saved to `agents/overleaf-agent/data/overleaf_session.json`.

### Step 2 — Copy the session file to the server

```bash
scp agents/overleaf-agent/data/overleaf_session.json user@yourserver:/tmp/
```

### Step 3 — Deploy and seed the volume

```bash
# On the server
docker compose up overleaf-agent -d

docker cp /tmp/overleaf_session.json \
    lpm-overleaf-agent:/app/data/overleaf_session.json

rm /tmp/overleaf_session.json   # clean up
```

The named volume now holds the session. The agent will use it for all requests
and automatically refresh it every 3 days as long as Overleaf doesn't force a
re-login.

---

## Session expiry and renewal

| Situation | What happens |
|---|---|
| Session < 3 days old | Used as-is, no HTTP check |
| Session > 3 days old | Agent validates via HTTP; resets mtime if still valid |
| Session truly expired | File deleted; next request triggers browser login via Xvfb |
| Overleaf forces re-login | Login attempt runs inside Docker using Xvfb (virtual display) |
| Overleaf shows CAPTCHA during auto-login | Login fails with `cannot_verify_user_not_robot`; manual re-seeding required |

### When to manually re-seed

You will need to repeat the seeding process if:

- Overleaf invalidates the session (rare — usually only after a password change
  or a suspicious-login detection).
- You rotate `OVERLEAF_EMAIL` or `OVERLEAF_PASSWORD`.
- The `overleaf_agent_data` Docker volume is deleted (e.g. `docker compose down -v`).

To re-seed on a live server:

```bash
# Locally
bash agents/overleaf-agent/setup-session-docker.sh

# Copy to server and inject
scp agents/overleaf-agent/data/overleaf_session.json user@yourserver:/tmp/
ssh user@yourserver \
  "docker cp /tmp/overleaf_session.json lpm-overleaf-agent:/app/data/overleaf_session.json && rm /tmp/overleaf_session.json"
```

---

## Environment variables required

```env
OVERLEAF_EMAIL=your@email.com
OVERLEAF_PASSWORD=yourpassword
```

These are used by the session seeder and as a fallback if the session file is
missing or expired. They must be set in the root `.env` file before running
`docker compose up`.
