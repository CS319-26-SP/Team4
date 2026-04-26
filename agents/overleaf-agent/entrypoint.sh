#!/bin/sh
# Start virtual display so Playwright can run non-headless (bypasses Overleaf CAPTCHA).
# This entrypoint runs regardless of what CMD is used, so both the uvicorn service
# and one-off commands (python run_review.py) always have a working DISPLAY.
Xvfb :99 -screen 0 1920x1080x24 -ac >/dev/null 2>&1 &
sleep 1
export DISPLAY=:99
exec "$@"
