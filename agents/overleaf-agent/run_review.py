#!/usr/bin/env python3
"""
Smoke test for the Overleaf review pipeline.

Usage (inside Docker):
    docker compose run --rm overleaf-agent python run_review.py
    docker compose run --rm overleaf-agent python run_review.py --url https://www.overleaf.com/project/...
    docker compose run --rm overleaf-agent python run_review.py --add-comments

Usage (local venv, from agents/overleaf-agent/):
    python run_review.py --url https://www.overleaf.com/project/...

Reads OVERLEAF_URL from .env if --url is not provided.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.config import settings
from models.schemas import ReviewResult
from services.ai_reviewer import generate_review_for_files
from services.editor import post_comment
from services.scraper import (
    extract_project_files,
    order_project_files,
    _DATA_DIR,
)

SESSION_FILE = Path(_DATA_DIR) / "overleaf_session.json"


def _get_url(cli_url: str | None) -> str:
    url = cli_url or os.getenv("OVERLEAF_URL", "").strip().strip('"')
    if not url:
        raise SystemExit("Provide --url or set OVERLEAF_URL in .env")
    return url


async def _build_context(browser):
    if SESSION_FILE.exists():
        print(f"[auth] Reusing saved session from {SESSION_FILE}")
        with SESSION_FILE.open("r", encoding="utf-8") as f:
            state = json.load(f)
        return await browser.new_context(storage_state=state)
    return await browser.new_context(
        user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )


async def _handle_auth_if_needed(context, page, current_url: str) -> None:
    """Called after navigating to the project URL. Logs in via browser if redirected."""
    if "login" not in current_url.lower() and "restricted" not in current_url.lower():
        return
    if not (settings.overleaf_email and settings.overleaf_password):
        raise RuntimeError("Auth required but OVERLEAF_EMAIL/OVERLEAF_PASSWORD not set in .env")

    print("[auth] Redirected to login — logging in via browser (Xvfb non-headless bypasses CAPTCHA)...")

    # Remove stale session so _login_to_overleaf starts fresh
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()

    from services.scraper import _login_to_overleaf
    await _login_to_overleaf(page)

    state = await context.storage_state()
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    with SESSION_FILE.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    print(f"[auth] Session saved to {SESSION_FILE}")


async def run(url: str, add_comments: bool) -> None:
    started = time.monotonic()

    playwright = await async_playwright().start()
    use_headless = not bool(os.environ.get("DISPLAY"))
    print(f"[browser] headless={use_headless} (DISPLAY={os.environ.get('DISPLAY', 'unset')})")
    browser = await playwright.chromium.launch(
        headless=use_headless,
        args=[
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
        ],
    )

    files_found = 0
    findings_generated = 0
    comments_posted = 0
    comments_failed = 0

    try:
        context = await _build_context(browser)
        page = await context.new_page()
        await page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        print(f"[scraper] Navigating to {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(3000)

        current = page.url
        print(f"[scraper] Landed on: {current}")

        # Handle auth if redirected — login via browser, then navigate back
        await _handle_auth_if_needed(context, page, current)
        if "login" in current.lower() or "restricted" in current.lower():
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(3000)
            current = page.url
            print(f"[scraper] URL after auth: {current}")
            if "login" in current.lower() or "restricted" in current.lower():
                raise RuntimeError(f"Auth failed — still on {current}.")

        # Wait for the editor to fully initialize before scraping the file tree.
        print("[scraper] Waiting for editor to load...")
        try:
            await page.wait_for_selector(
                ".cm-content, .CodeMirror-code, textarea, .file-tree, [role='tree']",
                timeout=30000,
            )
        except Exception:
            pass
        await page.wait_for_timeout(3000)

        import os as _os
        _screenshot_path = _os.path.join(_os.environ.get("AGENT_DATA_DIR", "/app/data"), "debug_editor.png")
        await page.screenshot(path=_screenshot_path, full_page=False)
        print(f"[scraper] Screenshot saved to {_screenshot_path}")

        print("[scraper] Extracting project files...")
        file_map = await extract_project_files(page)
        ordered_files = order_project_files(file_map)
        tex_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".tex")]
        files_found = len(tex_files)
        print(f"[scraper] Found {files_found} .tex file(s): {[n for n, _ in tex_files]}")

        if not tex_files:
            raise RuntimeError("No .tex files found. Check that the URL points to an Overleaf editor.")

        print(f"[ai] Generating review with model={settings.gemini_model}...")
        review_data = await generate_review_for_files(tex_files)
        review = ReviewResult.model_validate(review_data)
        findings_generated = len(review.findings)
        print(f"[ai] Generated {findings_generated} finding(s), score={review_data.get('overall_score')}")

        if add_comments:
            print("[editor] Posting comments to Overleaf...")
            # Reload the page so the review panel is fully initialized before posting.
            # Without this, the first comment always fails because the panel hasn't
            # been activated by Overleaf's React runtime yet.
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_timeout(3000)
            from services.editor import _ensure_reviewing_mode
            await _ensure_reviewing_mode(page)
            await page.wait_for_timeout(800)
            for finding in review.findings:
                posted = await post_comment(page, finding, file_map={n: t for n, t in ordered_files})
                if posted:
                    comments_posted += 1
                else:
                    comments_failed += 1
                await page.wait_for_timeout(300)

        elapsed = time.monotonic() - started

        print()
        print("=" * 60)
        print("  Overleaf Review Smoke Test — Results")
        print("=" * 60)
        print(f"  url:               {url}")
        print(f"  model:             {settings.gemini_model}")
        print(f"  files_found:       {files_found}")
        print(f"  findings:          {findings_generated}")
        print(f"  overall_score:     {review_data.get('overall_score', 'n/a')}")
        if add_comments:
            print(f"  comments_posted:   {comments_posted}")
            print(f"  comments_failed:   {comments_failed}")
        print(f"  elapsed_sec:       {elapsed:.1f}")
        print("=" * 60)

        if findings_generated:
            print("\nTop findings:")
            for i, f in enumerate(review.findings[:10], 1):
                sev = f.severity if hasattr(f, "severity") else f.model_dump().get("severity", "?")
                issue = f.issue if hasattr(f, "issue") else f.model_dump().get("issue", "")
                anchor = f.anchor_text if hasattr(f, "anchor_text") else f.model_dump().get("anchor_text", "")
                print(f"  {i:2}. [{sev:10}] {issue[:70]}")
                if anchor:
                    print(f"            anchor: \"{anchor[:60]}\"")

    finally:
        await browser.close()
        await playwright.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Overleaf review smoke test")
    parser.add_argument("--url", help="Overleaf project URL (overrides OVERLEAF_URL in .env)")
    parser.add_argument("--add-comments", action="store_true", help="Post findings as comments in Overleaf")
    args = parser.parse_args()

    target_url = _get_url(args.url)
    asyncio.run(run(target_url, args.add_comments))


if __name__ == "__main__":
    main()
