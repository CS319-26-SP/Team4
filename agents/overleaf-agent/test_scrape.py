#!/usr/bin/env python3
"""
Quick scraper smoke-test — prints char count, line count, and first/last 30 lines
for every file the scraper finds, so we can verify full-document capture.

Usage (inside container):
    python test_scrape.py <overleaf_url>
"""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from services.scraper import scrape_overleaf


async def main(url: str) -> None:
    print(f"[test] Scraping: {url}", flush=True)
    ordered_files, page, context = await scrape_overleaf(url)

    print(f"\n[test] Found {len(ordered_files)} file(s)\n{'='*60}", flush=True)
    for name, text in ordered_files:
        lines = text.splitlines()
        print(f"\nFile : {name}")
        print(f"Chars: {len(text)}  Lines: {len(lines)}")
        print("--- first 30 lines ---")
        for i, l in enumerate(lines[:30], 1):
            print(f"  {i:3}: {l}")
        print("--- last 30 lines ---")
        for i, l in enumerate(lines[-30:], max(1, len(lines) - 29)):
            print(f"  {i:3}: {l}")
        print(f"{'='*60}")

    if page:
        await page.close()
    if context:
        await context.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_scrape.py <overleaf_url>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1]))
