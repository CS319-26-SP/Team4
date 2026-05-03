#!/usr/bin/env python3
"""
Smoke test for the Overleaf review pipeline.

Usage (inside Docker):
    docker compose run --rm overleaf-agent python run_review.py
    docker compose run --rm overleaf-agent python run_review.py --url https://www.overleaf.com/project/...
    docker compose run --rm overleaf-agent python run_review.py --no-comments

Reads OVERLEAF_URL from .env if --url is not provided.
"""

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services import pipeline


def _get_url(cli_url: str | None) -> str:
    """Resolve the target Overleaf URL from CLI args or the environment.

    Falls back to the ``OVERLEAF_URL`` environment variable (with surrounding
    quotes stripped, since ``.env`` files sometimes wrap values) when no
    ``--url`` argument is provided.

    Args:
        cli_url: URL passed via the ``--url`` command-line flag, or ``None``.

    Returns:
        The resolved Overleaf project URL as a non-empty string.

    Raises:
        SystemExit: If neither ``cli_url`` nor ``OVERLEAF_URL`` produces a
            non-empty value.
    """
    url = cli_url or os.getenv("OVERLEAF_URL", "").strip().strip('"')
    if not url:
        raise SystemExit("Provide --url or set OVERLEAF_URL in .env")
    return url


async def main_async(url: str, add_comments: bool) -> None:
    """Run the Overleaf review pipeline once and print a human-readable summary.

    Drives :func:`services.pipeline.run` end-to-end and pretty-prints the
    aggregate counters (files/sections processed, comments posted/failed,
    references checked) along with up to ten findings and ten invalid
    references. Intended for smoke-testing from the command line.

    Args:
        url: Full Overleaf project URL.
        add_comments: When ``True``, posts findings as comments back to the
            project; when ``False``, runs a dry-run review only.
    """
    started = time.monotonic()
    print(f"[run] starting review for {url} (add_comments={add_comments})")
    result = await pipeline.run(url, add_comments=add_comments)
    elapsed = time.monotonic() - started

    print()
    print("=" * 60)
    print("  Overleaf Review Pipeline — Results")
    print("=" * 60)
    print(f"  files_processed:    {result.files_processed}")
    print(f"  sections_processed: {result.sections_processed}")
    print(f"  sections_failed:    {result.sections_failed}")
    print(f"  comments_posted:    {result.comments_posted}")
    print(f"  comments_failed:    {result.comments_failed}")
    print(f"  ref_checks:         {len(result.reference_checks)}")
    invalid = [c for c in result.reference_checks if c.status == "invalid"]
    print(f"  refs_invalid:       {len(invalid)}")
    print(f"  elapsed_sec:        {elapsed:.1f}")
    print("=" * 60)

    if result.findings:
        print("\nTop findings:")
        for i, f in enumerate(result.findings[:10], 1):
            print(f"  {i:2}. [{f.tag}] {f.message[:70]}")
            if f.quote:
                print(f'            quote: "{f.quote[:60]}"')

    if invalid:
        print("\nInvalid references:")
        for c in invalid[:10]:
            print(f"  - {c.citation_key}: {c.reason}")


def main() -> None:
    """Parse command-line arguments and dispatch :func:`main_async`.

    Recognised flags:

    * ``--url`` — Overleaf project URL (overrides ``OVERLEAF_URL``).
    * ``--no-comments`` — skip posting comments and run a dry-run review.
    """
    parser = argparse.ArgumentParser(description="Overleaf review smoke test")
    parser.add_argument("--url", help="Overleaf project URL (overrides OVERLEAF_URL in .env)")
    parser.add_argument(
        "--no-comments",
        action="store_true",
        help="Skip posting comments to Overleaf (review only)",
    )
    args = parser.parse_args()

    target_url = _get_url(args.url)
    asyncio.run(main_async(target_url, add_comments=not args.no_comments))


if __name__ == "__main__":
    main()
