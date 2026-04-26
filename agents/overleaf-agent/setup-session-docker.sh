#!/usr/bin/env bash
# Docker-native Overleaf session setup using noVNC.
# No local Playwright or browser install needed.
#
# Usage:
#   cd <repo-root>
#   bash agents/overleaf-agent/setup-session-docker.sh
#
# Then open http://localhost:6080/vnc.html in your browser.
# You will see a Chromium window. Log in to Overleaf and solve the CAPTCHA.
# The session is saved automatically to agents/overleaf-agent/data/overleaf_session.json.
# After that, docker compose run --rm overleaf-agent python run_review.py works with no CAPTCHA.

set -e

cd "$(git rev-parse --show-toplevel)"

echo "==> Building overleaf-agent image (if needed)..."
docker compose build overleaf-agent

echo ""
echo "==> Starting session setup container with noVNC on port 6080..."
echo ""
echo "  Open this URL in your browser:"
echo "  http://localhost:6080/vnc.html"
echo ""
echo "  A Chromium window will appear. Log in to Overleaf and solve the CAPTCHA."
echo "  The session is saved automatically. Press Ctrl+C when done."
echo ""

docker compose run --rm \
  -p 6080:6080 \
  overleaf-agent \
  sh -c '
    x11vnc -display :99 -nopw -forever -listen 0.0.0.0 -port 5900 >/dev/null 2>&1 &
    websockify --web /usr/share/novnc 6080 localhost:5900 >/dev/null 2>&1 &
    sleep 1
    python setup_session.py
  '

echo ""
echo "Session saved to agents/overleaf-agent/data/overleaf_session.json"
echo ""
echo "Run the review:"
echo "  docker compose run --rm overleaf-agent python run_review.py --add-comments"
