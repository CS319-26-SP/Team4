#!/bin/sh
# Start virtual display so Playwright can run non-headless (bypasses Overleaf CAPTCHA).
# This entrypoint runs regardless of what CMD is used, so both the uvicorn service
# and one-off commands (python run_review.py) always have a working DISPLAY.

# Remove any stale lock from a previous crash so Xvfb can bind :99 cleanly.
rm -f /tmp/.X99-lock

Xvfb :99 -screen 0 1920x1080x24 -ac &

# Poll for the X socket instead of a fixed sleep â€” succeeds as soon as Xvfb is ready.
i=0
while [ ! -S /tmp/.X11-unix/X99 ]; do
    i=$((i + 1))
    if [ $i -ge 30 ]; then
        echo "[entrypoint] WARNING: Xvfb failed to start after 15s" >&2
        break
    fi
    sleep 0.5
done

export DISPLAY=:99
exec "$@"
