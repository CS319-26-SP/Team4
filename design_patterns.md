# Design Patterns in Ready2Review

This document outlines the architectural design patterns implemented across the Ready2Review codebase to ensure scalability, maintainability, and clean separation of concerns.

---

## 1. Dependency Injection
**Location:** 
* `backend/app/core/db.py` (`get_db_session`)
* `backend/app/core/dependencies.py` (`get_current_user`)
* `backend/app/api/v1/labs/dependencies.py` (`get_active_lab`, `get_current_director_lab`)
* Declared via FastAPI's `Depends()` in every protected route.

**Purpose:** 
Routes require an authenticated user, an async DB session, and a validated active lab context for almost every call. Hard-coding these lookups in each handler would duplicate authentication logic and make unit testing difficult. Injecting them as parameters keeps handlers focused on business logic, facilitates swapping sessions for mocks in tests, and centralizes security logic.

---

## 2. Repository / Service Layer
**Location:** 
* `backend/app/api/v1/auth/service.py`
* `backend/app/api/v1/labs/service.py`
* `backend/app/api/v1/dashboard/service.py`
* `backend/app/api/v1/auth/papers/service.py`

**Purpose:** 
Routers function as an API contract (parsing input and returning responses) while all SQLAlchemy query logic is encapsulated in the Service layer. This ensures that query changes—such as fixing N+1 issues or adding eager loading—do not affect HTTP code. Additionally, service functions (like paper-fetch logic) are reused across different views (e.g., author vs. reviewer).

---

## 3. Singleton (Module-Level Instances)
**Location:** 
* `backend/app/core/config.py` (`settings = Settings()`)
* `agents/overleaf-agent/core/config.py`
* `agents/overleaf-agent/services/job_manager.py` (`job_manager = JobManager()`)
* `agents/overleaf-agent/services/ai_provider.py` (`ai_provider = AIProvider()`)

**Purpose:** 
Configuration settings are read from `.env` once at startup and must remain consistent. Recreating them per request would be inefficient and risk inconsistent states. For the Overleaf Agent, the `JobManager` must be a single instance to maintain a unified in-memory job registry across different requests.

---

## 4. Strategy (Pluggable AI Provider)
**Location:** 
* `agents/overleaf-agent/services/ai_provider.py` 
* `AIProvider.generate_text()` dispatches to specific providers based on `settings.ai_provider`.

**Purpose:** 
This pattern allows the system to switch between **Gemini** (for production), **Ollama** (for local offline testing), or **NVIDIA NIM** via a single environment variable. The core reviewer logic remains agnostic of the underlying model, making it easy to add new providers without rewriting existing code.

---

## 5. Facade (Frontend API Client)
**Location:** 
* `frontend/src/services/api.js` (`apiRequest()` wrapper)
* `frontend/src/services/auth.js`
* `frontend/src/services/lab-api.js`

**Purpose:** 
The Facade provides a simplified interface for the frontend components. `apiRequest()` handles header construction (Authorization, `X-Lab-Id`), token retrieval from `localStorage`, and error normalization. This prevents individual pages from having to manage low-level fetch details and ensures lab-scoping headers are never omitted.

---

## 6. Template Method (Email Rendering)
**Location:** 
* `backend/app/utils/email.py` 
* `_base_html()` defines the skeleton, while specific senders (verification, welcome, decision, etc.) fill the content slots.

**Purpose:** 
To maintain consistent branding and styling across all transactional emails. Instead of duplicating HTML across multiple functions, the Template Method centralizes the layout. Any visual updates to the header or footer are applied globally by editing a single base template.

---

## 7. Chain of Responsibility (Composable Auth Guards)
**Location:** 
* `backend/app/api/v1/labs/dependencies.py`
* Chaining: `get_active_lab` → `get_active_non_guest_member` → `get_current_director_lab`.

**Purpose:** 
Different endpoints require varying levels of authorization. Viewing papers is open to all members, while changing settings requires Director-level access. By chaining these dependencies, the system can short-circuit a request with the appropriate `403 Forbidden` error at whichever link in the chain fails, avoiding massive, redundant "mega-check" functions.

---

## 8. Background Job / Producer–Consumer
**Location:** 
* `agents/overleaf-agent/api/routes.py` (returns `202 Accepted`)
* `agents/overleaf-agent/services/job_manager.py` (lifecycle tracking)

**Purpose:** 
The Overleaf pipeline (scraping, AI analysis, and comment posting) can take several minutes. Holding an HTTP connection open would lead to timeouts. Decoupling the submission from the execution allows the API to remain responsive. Clients receive a `job_id` immediately and poll for the status, ensuring a smooth user experience for long-running tasks.