FROM python:3.12-slim

# Playwright Chromium system dependencies + Xvfb for virtual display (avoids CAPTCHA)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libxkbcommon0 \
    libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 \
    libpango-1.0-0 libpangocairo-1.0-0 libgtk-3-0 libx11-xcb1 \
    ca-certificates fonts-liberation wget \
    xvfb x11-utils \
    x11vnc novnc websockify \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Chromium browser for Playwright
RUN playwright install chromium

COPY . .

# Persistent data volume mount point (session file, debug screenshots)
RUN mkdir -p /app/data
ENV AGENT_DATA_DIR=/app/data

# Virtual display so Chromium runs non-headless (bypasses Overleaf CAPTCHA)
ENV DISPLAY=:99

RUN chmod +x /app/entrypoint.sh

EXPOSE 8001
# noVNC web interface for session setup (open http://localhost:6080/vnc.html)
EXPOSE 6080

# entrypoint.sh starts Xvfb on :99 then execs whatever CMD is given.
# This ensures Xvfb is running for both the service and one-off commands
# (e.g. docker compose run --rm overleaf-agent python run_review.py).
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
