#!/usr/bin/env python3
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.config import settings
from models.schemas import ReviewResult
from services.ai_reviewer import generate_review_for_files
from services.editor import post_comment
from services.scraper import extract_project_files, order_project_files


SESSION_FILE = ROOT_DIR / "overleaf_session.json"


def _get_test_url(cli_url: str | None) -> str:
    return cli_url or os.getenv("OVERLEAF_TEST_URL", "").strip()


async def _load_session_context(browser):
    if SESSION_FILE.exists():
        with SESSION_FILE.open("r", encoding="utf-8") as handle:
            storage_state = json.load(handle)
        return await browser.new_context(storage_state=storage_state)

    return await browser.new_context(viewport={"width": 1920, "height": 1080})


async def _save_session(context) -> None:
    storage_state = await context.storage_state()
    with SESSION_FILE.open("w", encoding="utf-8") as handle:
        json.dump(storage_state, handle, indent=2)


async def _login_if_needed(page) -> None:
    if settings.overleaf_email is None or settings.overleaf_password is None:
        return

    if "login" not in page.url.lower():
        return

    await page.fill('#email, input[name="email"]', settings.overleaf_email)
    await page.fill('#password, input[name="password"]', settings.overleaf_password)
    await page.click('form button[type="submit"], button:has-text("Login")')
    await page.wait_for_timeout(3000)


async def run_smoke(url: str) -> None:
    started = time.monotonic()
    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(headless=False, args=["--start-maximized"])

    files_found = 0
    findings_generated = 0
    comments_posted = 0
    comments_failed = 0

    try:
        context = await _load_session_context(browser)
        page = await context.new_page()

        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(2500)
        await _login_if_needed(page)
        await page.wait_for_timeout(3000)
        await _save_session(context)

        file_map = await extract_project_files(page)
        ordered_files = order_project_files(file_map)
        tex_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".tex")]
        files_found = len(tex_files)

        review_data = await generate_review_for_files(tex_files)
        review = ReviewResult.model_validate(review_data)
        findings_generated = len(review.findings)

        for finding in review.findings:
            posted = await post_comment(page, finding, file_map=file_map)
            if posted:
                comments_posted += 1
            else:
                comments_failed += 1
            await page.wait_for_timeout(300)

        elapsed = time.monotonic() - started
        print("=" * 60)
        print("Overleaf Deep Review Smoke Report")
        print("=" * 60)
        print(f"files_found: {files_found}")
        print(f"findings_generated: {findings_generated}")
        print(f"comments_posted: {comments_posted}")
        print(f"comments_failed: {comments_failed}")
        print(f"time_elapsed_sec: {elapsed:.2f}")

    finally:
        await browser.close()
        await playwright.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Overleaf deep review smoke test")
    parser.add_argument("--url", help="Overleaf project URL")
    args = parser.parse_args()

    target_url = _get_test_url(args.url)
    if not target_url:
        raise SystemExit("Provide --url or set OVERLEAF_TEST_URL")

    asyncio.run(run_smoke(target_url))


if __name__ == "__main__":
    main()
