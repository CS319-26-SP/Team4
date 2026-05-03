#!/usr/bin/env python3
"""
One-time session setup for Overleaf authentication.

Run this ONCE on your local machine (not in Docker) to solve the reCAPTCHA
manually in a real browser window. The session is saved and Docker reuses it.

Usage:
    pip install playwright && playwright install chromium
    python agents/overleaf-agent/setup_session.py
    # A real browser window opens — log in and solve the CAPTCHA
    # Once logged in, close the browser or press Ctrl+C
    # The session is saved to agents/overleaf-agent/data/overleaf_session.json
"""

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

DATA_DIR = ROOT_DIR / "data"
SESSION_FILE = DATA_DIR / "overleaf_session.json"

from playwright.async_api import async_playwright
from core.config import settings


async def setup() -> None:
    """Open a real Chromium window so the user can solve Overleaf's reCAPTCHA once.

    Workflow:

    1. Ensures ``DATA_DIR`` exists, then launches a non-headless Playwright
       Chromium with anti-automation flags so Overleaf does not refuse the
       login.
    2. Pre-fills the ``OVERLEAF_EMAIL`` / ``OVERLEAF_PASSWORD`` from settings
       on the login page so the user only needs to solve the CAPTCHA and
       click "Log in".
    3. Polls the page URL for up to five minutes, waiting until it is no
       longer on the ``login`` or ``restricted`` page.
    4. Persists ``context.storage_state()`` (cookies + localStorage) to
       ``data/overleaf_session.json`` so the headless Docker run can reuse
       the authenticated session.

    Side effects:
        - Creates ``DATA_DIR`` if missing.
        - Writes ``SESSION_FILE`` with the captured browser state.
        - Calls ``sys.exit(1)`` if the login does not complete in time.

    Raises:
        SystemExit: If the login times out before the user reaches the editor.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    overleaf_url = os.getenv("OVERLEAF_URL", "").strip().strip('"') or "https://www.overleaf.com/login"
    print(f"Target URL: {overleaf_url}")
    print()
    print("A real browser window will open.")
    print("Log in to Overleaf and solve the CAPTCHA manually.")
    print("Once you are logged in and can see the editor, press ENTER here.")
    print()

    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(
        headless=False,
        args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
    )
    context = await browser.new_context(
        viewport=None,
        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    )
    await context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page = await context.new_page()

    # Pre-fill credentials so the user only has to solve the CAPTCHA
    await page.goto("https://www.overleaf.com/login", wait_until="domcontentloaded")
    await page.wait_for_timeout(1500)

    if settings.overleaf_email:
        try:
            await page.locator('#email, input[name="email"]:not([id*="contact"])').first.fill(settings.overleaf_email)
            print(f"Pre-filled email: {settings.overleaf_email}")
        except Exception:
            pass

    if settings.overleaf_password:
        try:
            await page.locator('#password, input[name="password"]:not([id*="contact"])').first.fill(settings.overleaf_password)
            print("Pre-filled password.")
        except Exception:
            pass

    print()
    print(">>> Click 'Log in' in the browser and solve the CAPTCHA <<<")
    print("    Waiting automatically until you are logged in...")
    print()

    # Poll until we leave the login page (up to 5 minutes)
    for _ in range(300):
        await asyncio.sleep(1)
        if "login" not in page.url.lower() and "restricted" not in page.url.lower():
            break
    else:
        print("ERROR: Timed out waiting for login. Aborting.")
        await browser.close()
        await playwright.stop()
        sys.exit(1)

    print(f"Current URL: {page.url}")

    # Save session
    state = await context.storage_state()
    with SESSION_FILE.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)

    cookie_count = len(state.get("cookies", []))
    print()
    print(f"Session saved to: {SESSION_FILE}")
    print(f"Cookies captured: {cookie_count}")
    print()
    print("You can now run the Docker test:")
    print("  docker compose run --rm overleaf-agent python run_review.py")

    await browser.close()
    await playwright.stop()


if __name__ == "__main__":
    asyncio.run(setup())
