# AGENTS.md

## Essential Setup

```bash
# Activate venv BEFORE running any commands
source .venv/bin/activate

# Install Playwright browsers (required after pip install)
playwright install chromium
```

## Run the App

```bash
uvicorn main:app --reload
```

## Environment

Create `.env` from `.env.example` with required variables:
- `GEMINI_API_KEY` - required for AI reviews
- `OVERLEAF_EMAIL` / `OVERLEAF_PASSWORD` - for private docs

## Key Facts

- **In-memory DB only**: Data lost on restart. `fake_db` in `api/routes.py:18`
- **Background processing**: Submit returns 202, poll via GET for status
- **Playwright per-request**: Browser launched per scrape, no pooling
- **Auto-auth**: Scraper detects login redirects and authenticates automatically

## No Tests

Repo has no test suite. Run the API manually with curl to verify changes.