FROM python:3.12-slim

# Playwright Chromium system deps + Xvfb for the auth fallback (non-headless bypasses CAPTCHA).
RUN apt-get update && apt-get install -y --no-install-recommends \
        libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libxkbcommon0 \
        libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 \
        libpango-1.0-0 libpangocairo-1.0-0 libgtk-3-0 libx11-xcb1 \
        ca-certificates fonts-liberation wget \
        xvfb x11-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Layer 1 — Python deps (cached separately from app code)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Layer 2 — Chromium binary (cached unless playwright version changes)
RUN playwright install chromium

# Layer 3 — app code (changes most often)
COPY . .

RUN mkdir -p /app/runtime-data
ENV AGENT_DATA_DIR=/app/runtime-data
ENV DISPLAY=:99
ENV PYTHONUNBUFFERED=1

RUN chmod +x /app/entrypoint.sh

EXPOSE 8001

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
