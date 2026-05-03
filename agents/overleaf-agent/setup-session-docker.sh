#!/usr/bin/env bash
# Open a headed Chromium window, log in to Overleaf, and save the session.
# Uses uv + Python 3.13 locally (only installs playwright — no full requirements).
#
# Usage:
#   bash agents/overleaf-agent/setup-session-docker.sh

set -e
AGENT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$AGENT_DIR/.venv-setup"

if [ ! -d "$VENV" ]; then
    echo "==> Creating venv with Python 3.13..."
    uv venv --python 3.13 "$VENV"
    echo "==> Installing playwright..."
    uv pip install --python "$VENV/bin/python" playwright
    "$VENV/bin/playwright" install chromium
fi

# Read credentials from .env at repo root
REPO_ROOT="$(cd "$AGENT_DIR/../.." && pwd)"
EMAIL=$(grep -E '^OVERLEAF_EMAIL=' "$REPO_ROOT/.env" 2>/dev/null | cut -d= -f2- | tr -d '"')
PASS=$(grep -E '^OVERLEAF_PASSWORD=' "$REPO_ROOT/.env" 2>/dev/null | cut -d= -f2- | tr -d '"')
SESSION_FILE="$AGENT_DIR/data/overleaf_session.json"
mkdir -p "$AGENT_DIR/data"

echo ""
echo "==> Opening browser — log in as $EMAIL"
echo ""

"$VENV/bin/python" - "$EMAIL" "$PASS" "$SESSION_FILE" <<'EOF'
import asyncio, json, sys
from playwright.async_api import async_playwright

async def main(email, password, session_file):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, args=["--start-maximized"])
        ctx = await browser.new_context(viewport=None)
        page = await ctx.new_page()
        await page.goto("https://www.overleaf.com/login", wait_until="domcontentloaded")
        await page.wait_for_timeout(1500)
        try:
            await page.locator('input[name="email"]').first.fill(email)
            await page.locator('input[name="password"]').first.fill(password)
        except Exception:
            pass
        print(">>> Solve the CAPTCHA and click Log in — waiting...")
        for _ in range(300):
            await asyncio.sleep(1)
            if "login" not in page.url.lower():
                break
        state = await ctx.storage_state()
        with open(session_file, "w") as f:
            json.dump(state, f, indent=2)
        print(f"Session saved — {len(state.get('cookies', []))} cookies")
        await browser.close()

asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3]))
EOF

echo ""
echo "Done. Session saved to agents/overleaf-agent/data/overleaf_session.json"
