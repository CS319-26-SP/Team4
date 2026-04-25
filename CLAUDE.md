# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

This is a FastAPI-based web service that accepts Overleaf document URLs, scrapes LaTeX content using Playwright, and uses Google's Gemini AI to generate academic reviews. The API follows an async background processing pattern where submissions are accepted immediately and processed asynchronously.

## Development Commands

### Running the Application

```bash
# Activate virtual environment
source .venv/bin/activate  # On Unix/macOS
# or
.venv\Scripts\activate  # On Windows

# Run the FastAPI server
uvicorn main:app --reload

# Run on a specific host/port
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### Environment Setup

The application requires a `.env` file with:
```
GEMINI_API_KEY=your_api_key_here
OVERLEAF_EMAIL=your_overleaf_email@example.com
OVERLEAF_PASSWORD=your_overleaf_password
```

- **GEMINI_API_KEY**: Required for AI review generation via Google Gemini
- **OVERLEAF_EMAIL** & **OVERLEAF_PASSWORD**: Required for accessing private/restricted Overleaf documents

These are loaded via `core/config.py` using `python-dotenv`.

## Architecture

### Request Flow

1. **POST /api/v1/submissions** - User submits an Overleaf URL
   - Returns immediately with a `submission_id` (202 Accepted)
   - Spawns background task via FastAPI's `BackgroundTasks`

2. **Background Processing** (`process_submission` in `api/routes.py`)
   - Uses `services/scraper.py` to extract LaTeX from Overleaf via Playwright
   - Uses `services/ai_reviewer.py` to generate review via Gemini API
   - Updates in-memory `fake_db` with results

3. **GET /api/v1/submissions/{submission_id}** - Poll for results
   - Returns status: PENDING → PROCESSING → COMPLETED/FAILED

### Key Components

**Data Storage**: Uses in-memory `fake_db` dict (line 16 in `api/routes.py`). Not persistent across restarts.

**Scraper Strategy** (`services/scraper.py`):
- Launches headless Chromium via Playwright
- Detects if URL requires authentication (redirects to login page)
- If authentication needed, logs in using `OVERLEAF_EMAIL` and `OVERLEAF_PASSWORD` from config
- After login, navigates back to the original document URL
- Tries multiple selectors in order: `.cm-content` → `.CodeMirror-code` → `textarea`
- 60s page load timeout, 30s selector wait timeout
- Supports both public and private/restricted Overleaf documents

**AI Review** (`services/ai_reviewer.py`):
- Supports both modern `google.genai` SDK and legacy `google.generativeai`
- Extracts JSON from model response (handles markdown code fences)
- Validates against `ReviewResult` schema (Pydantic)
- Returns structured review: `overall_score` (0-100), `major_issues[]`, `typos[]`

**Error Handling**:
- Global exception handlers in `main.py` convert all exceptions to consistent JSON error format
- Uses `ErrorResponse` and `SuccessResponse[T]` generic wrappers from `models/schemas.py`

### Project Structure

```
api/
  routes.py          # API endpoints and background task orchestration
core/
  config.py          # Settings/environment variable loading
models/
  schemas.py         # Pydantic models for request/response validation
services/
  scraper.py         # Playwright-based Overleaf scraping
  ai_reviewer.py     # Gemini AI integration for review generation
main.py              # FastAPI app initialization, CORS, exception handlers
```

## Important Implementation Notes

- **Async Everywhere**: All endpoint handlers and service functions are `async`
- **Playwright Management**: The scraper creates and tears down browser instances per request (no connection pooling)
- **Overleaf Authentication**: Auto-detects if document requires login by checking for redirects to login/restricted pages
- **Gemini API Fallback**: The AI reviewer tries modern SDK first, falls back to legacy SDK on ImportError
- **JSON Extraction**: AI responses are parsed defensively - strips markdown fences and extracts JSON object boundaries
- **Type Safety**: Heavy use of Pydantic for validation; use `TypeVar` and `Generic` for type-safe response wrappers
- **CORS**: Configured to allow all origins (`allow_origins=["*"]`) for development

## Testing the API

```bash
# Submit a review request
curl -X POST http://localhost:8000/api/v1/submissions \
  -H "Content-Type: application/json" \
  -d '{"overleaf_url": "https://www.overleaf.com/read/..."}'

# Check status (use submission_id from previous response)
curl http://localhost:8000/api/v1/submissions/{submission_id}
```

## Dependencies

Key packages (installed in `.venv/`):
- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `pydantic` - Data validation
- `playwright` - Browser automation
- `google-generativeai` - Gemini AI SDK
- `python-dotenv` - Environment variable management
