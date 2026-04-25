# Repository Architecture Summary (LLM Handoff)

## 1) High-Level Architecture

### Primary function
This codebase is an async FastAPI service that:
1. Accepts an Overleaf document URL,
2. Uses Playwright to open/scrape the LaTeX source,
3. Uses an LLM (Gemini or Ollama) to generate structured review findings,
4. Optionally re-enters Overleaf and attempts to post inline comments,
5. Exposes submission status/results via polling endpoints.

### Overarching design pattern
- **Request + background job orchestration** (in-process, non-persistent):
  - `POST /api/v1/submissions` enqueues work via FastAPI `BackgroundTasks`.
  - `GET /api/v1/submissions/{id}` polls in-memory state.
- **Service-layer decomposition**:
  - `scraper` (browser/session/auth),
  - `ai_reviewer` (prompting + model IO + result merge),
  - `editor` (comment placement in Overleaf editor),
  - `reference_checker` (Crossref enrichment).
- **Schema-first IO** using Pydantic models for request/response and review payload validation.

### Runtime data flow (single submission)
`API route` → `scrape_overleaf` → `generate_review` → optional `add_inline_comments`/`add_inline_comments_advanced` → store result in `fake_db`.

---

## 2) Core Components (Directories & Key Files)

### `main.py`
- FastAPI app bootstrap.
- CORS setup.
- Includes API router under `/api/v1`.
- Global exception handler returning `ErrorResponse`.

### `api/routes.py`
- API boundary and background task orchestration.
- Defines:
  - `create_submission(...)` (`POST /submissions`)
  - `get_submission(...)` (`GET /submissions/{submission_id}`)
  - `process_submission(...)` (background worker function)
  - `_apply_comments_if_requested(...)` (switch for comment mode)
- Holds `fake_db: dict[str, dict]` (ephemeral submission state).

### `core/config.py`
- Environment-backed settings (`BaseSettings`) for:
  - `ai_provider` (`gemini` / `ollama`)
  - `gemini_api_key`
  - Ollama endpoint/model
  - Overleaf credentials

### `models/schemas.py`
- Contract models:
  - `SubmissionRequest`
  - `ReviewResult`, `ReviewFinding`, `DocumentMetadata`, `ReferenceFinding`
  - `SuccessResponse[T]`, `ErrorResponse`, submission status models
- Defines shape of LLM output and API responses.

### `services/ai_reviewer.py`
- Core review pipeline:
  - strips generated `% FINDING` lines,
  - extracts metadata,
  - splits large LaTeX into chunks,
  - builds prompts,
  - calls provider,
  - parses/validates JSON,
  - merges chunk-level outputs.
- Also runs reference verification and writes metadata to disk.

### `services/scraper.py`
- Playwright browser automation for Overleaf:
  - session restore/save (`overleaf_session.json`),
  - auth/login fallback,
  - LaTeX extraction from CM6/CM5/textarea selectors,
  - returns `(latex_text, page, context)` so editor actions can continue in same session.

### `services/editor.py`
- Finding-to-location heuristics (`anchor_text`, section, token scoring).
- Attempts native Overleaf comment creation by:
  - selecting text in editor,
  - opening comment composer via selectors/shortcuts/context menu,
  - filling and submitting comment.
- Entry points used by routes:
  - `add_inline_comments(...)`
  - `add_inline_comments_advanced(...)`.

### `services/reference_checker.py`
- Bibliography parsing + Crossref lookup.
- Produces `ReferenceFinding` list with confidence/status.

### `services/json_utils.py`
- Defensive JSON extraction/repair for LLM responses.

### `services/paper_info.py`
- Persists extracted metadata to `paper_info.json`.

### `tests/overleaf_deep_review_test.py`
- End-to-end interactive smoke script (visible browser).
- Opens Overleaf, generates review, and runs comment insertion.

---

## 3) Agent & LLM Integration (Exact Locations)

### Gemini client initialization
File: `services/ai_reviewer.py`
- Function: `_generate_text_gemini(prompt: str) -> str`
- Primary path:
  - `from google import genai`
  - `client = genai.Client(api_key=settings.gemini_api_key)`
  - `client.models.generate_content(model="gemini-2.5-pro", contents=prompt)`
- Fallback path (legacy SDK):
  - `import google.generativeai as legacy_genai`
  - `legacy_genai.configure(api_key=settings.gemini_api_key)`
  - `legacy_genai.GenerativeModel("gemini-2.5-flash").generate_content(prompt)`

### Decision loop structure (what acts as the “agent loop”)
There is **no autonomous planning agent framework** (no ReAct loop, no tool-planner class, no message-memory store).

The effective deterministic loop is inside `generate_review(...)`:
1. Build global state prompt once (`_extract_global_state`).
2. For each chunk in `_split_latex_into_chunks(...)`:
   - Build chunk prompt (`_build_review_prompt_with_global_state(...)`),
   - call model provider,
   - parse and validate JSON (`extract_json_object`, `ReviewResult.model_validate`),
   - append fallback empty result on parse failure.
3. Merge chunk outputs (`_merge_review_results`).

### Prompt/state management
- Prompt templates are inline string builders in `services/ai_reviewer.py`:
  - `_build_global_state_prompt(...)`
  - `_build_review_prompt_with_global_state(...)`
- Runtime state used across prompt calls:
  - `global_state` (JSON extracted from full document),
  - `document_metadata`,
  - per-chunk index/label.
- Submission execution state is in-memory `fake_db` in `api/routes.py`.

---

## 4) Tool / Function Registry (Current Reality)

### Important: no generic tool registry exists
The project does **not** currently have:
- a `tools` dictionary,
- function-calling schema registry,
- dynamic tool dispatch by model output.

Instead, “tools” are plain Python service functions called directly by orchestration code.

### Where functions are effectively registered/executed
- **Orchestration entrypoint**: `api/routes.py::process_submission(...)`
  - calls `scrape_overleaf(...)`
  - calls `generate_review(...)`
  - optionally calls `add_inline_comments(...)` or `add_inline_comments_advanced(...)`
- **Comment execution path**: `services/editor.py`
  - `_insert_finding_comment(...)`
  - `_insert_source_comment_at_line(...)`
  - `_open_overleaf_comment_composer(...)`
  - `_submit_overleaf_comment(...)`
  - `_open_and_submit_overleaf_comment(...)`

### Boundary implication for new feature
To add an explicit “Gemini agent with tool-calling,” you must introduce a new abstraction layer (e.g., `agent/` module) because current execution is static function chaining, not model-selected tool dispatch.

---

## 5) Existing Stack

### Backend language/runtime
- **Python 3.x**

### Frameworks/libraries
- **FastAPI** (web API)
- **Uvicorn** (ASGI server)
- **Pydantic / pydantic-settings** (schemas + config)
- **Playwright** (`playwright.async_api`) for browser automation
- **httpx** for async HTTP calls (Ollama + Crossref)
- **Google Gemini SDKs**:
  - modern: `google.genai`
  - fallback: `google.generativeai`

### External systems touched
- Overleaf web app (interactive automation)
- Gemini API (or local Ollama)
- Crossref API

---

## 6) System Boundaries & Constraints (For Another LLM)

### What this system already does well
- End-to-end path from URL submission → scrape → LLM analysis → structured output.
- Retains browser page/context after scraping so follow-up UI actions are possible.
- Has comment-placement heuristics (`anchor_text`, section/token scoring) reusable for Overleaf-native comments.

### Current architectural limitations
- No durable queue/database (`fake_db` only).
- No first-class agent planner or tool schema registry.
- Prompt templates are embedded in Python code (not versioned externally).
- Browser actions rely on volatile DOM selectors/shortcuts.

### Practical insertion point for “Gemini agent that navigates Overleaf and posts comments”
Recommended minimal-change integration point:
1. Keep `api/routes.py::process_submission(...)` as orchestrator.
2. Add a dedicated agent module (e.g., `services/overleaf_comment_agent.py`) that receives:
   - `page` (active Playwright page),
   - `latex_text`,
   - `ReviewResult.findings`.
3. Have this module expose tool-like functions for:
   - locate/select anchor,
   - open comment composer,
   - submit comment,
   - verify thread creation.
4. Optionally wrap these in a formal registry if true model-driven tool-calling is required.

---

## 7) Quick File-to-Responsibility Index

- `main.py`: API app bootstrap + middleware + exception envelope.
- `api/routes.py`: submission lifecycle and background job execution.
- `core/config.py`: env config.
- `models/schemas.py`: canonical contracts for request/response/review payloads.
- `services/scraper.py`: Overleaf auth/session/scraping.
- `services/ai_reviewer.py`: LLM prompts, provider calls, parsing, merge.
- `services/editor.py`: mapping findings to document anchors and posting comments.
- `services/reference_checker.py`: bibliography verification.
- `services/json_utils.py`: resilient JSON extraction.
- `tests/overleaf_deep_review_test.py`: integration smoke runner.
