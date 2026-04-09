# Frontend–Backend API Integration Guide

> **Base URL:** `http://localhost:8000/api/v1`
>
> **Swagger UI (live docs):** `http://localhost:8000/docs`
>
> **All requests/responses are JSON.** Set `Content-Type: application/json` on every request.

---

## Backend Folder Structure (for reference)

```
backend/
├── app/
│   ├── main.py                     # FastAPI app entry point
│   ├── core/
│   │   ├── config.py               # Environment settings
│   │   ├── db.py                   # Database connection
│   │   ├── security.py             # JWT + password hashing
│   │   └── dependencies.py         # Auth middleware (get_current_user)
│   ├── models/
│   │   ├── base.py                 # SQLAlchemy base class
│   │   └── user.py                 # User table + UserRole enum
│   ├── api/v1/
│   │   ├── health.py               # GET /health
│   │   └── auth/                   # Auth feature
│   │       ├── router.py           # Endpoint definitions
│   │       ├── schemas.py          # Request/Response JSON shapes
│   │       └── service.py          # Business logic
│   └── utils/                      # Shared helpers (pagination etc.)
├── tests/
├── alembic/                        # DB migrations
└── pyproject.toml                  # Python dependencies
```

---

## Authentication Flow

```
┌──────────┐        POST /auth/register         ┌──────────┐
│          │  ──────────────────────────────────► │          │
│          │        or POST /auth/login           │          │
│ Frontend │  ──────────────────────────────────► │ Backend  │
│          │                                      │          │
│          │  ◄────── { access_token, bearer }    │          │
│          │                                      │          │
│          │   GET /auth/me (with Bearer token)   │          │
│          │  ──────────────────────────────────► │          │
│          │  ◄────── { id, email, role, ... }    │          │
└──────────┘                                      └──────────┘
```

### How to store & send the token

```js
// After login/register → save the token
localStorage.setItem("access_token", data.access_token);

// For every authenticated request → attach the header
const token = localStorage.getItem("access_token");
fetch("/api/v1/auth/me", {
  headers: {
    Authorization: `Bearer ${token}`,
  },
});
```

---

## User Roles

| Role Value          | Description                                    |
| ------------------- | ---------------------------------------------- |
| `"author"`          | Can submit and manage papers                   |
| `"reviewer"`        | Reviews assigned papers                        |
| `"lab_director"`    | Assigns reviewers, monitors, approves/rejects  |
| `"system_admin"`    | Manages user roles, configures system settings |

Default role on registration is `"author"`.

---

## Endpoints

### 1. `POST /api/v1/auth/register`

Create a new user account.

**Request body:**

```json
{
  "email": "ege@bilkent.edu.tr",
  "password": "mypassword123",
  "full_name": "Ege Doe",
  "bilkent_id": "22001234",
  "role": "author"
}
```

| Field         | Type   | Required | Rules                                    |
| ------------- | ------ | -------- | ---------------------------------------- |
| `email`       | string | ✅       | Must be valid email format               |
| `password`    | string | ✅       | Min 8 chars, max 128 chars               |
| `full_name`   | string | ❌       | Optional, max 255 chars                  |
| `bilkent_id`  | string | ❌       | Optional, max 50 chars                   |
| `role`        | string | ❌       | Default: `"author"`. Options: `"author"`, `"reviewer"`, `"lab_director"`, `"system_admin"` |

**Success response:** `201 Created`

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR...",
  "token_type": "bearer"
}
```

**Error responses:**

| Status | When                            | Body                                              |
| ------ | ------------------------------- | ------------------------------------------------- |
| `409`  | Email already registered        | `{ "detail": "A user with this email already exists" }` |
| `422`  | Validation error (bad input)    | `{ "detail": [ { "msg": "...", "loc": [...] } ] }` |

---

### 2. `POST /api/v1/auth/login`

Authenticate and get a JWT token.

**Request body:**

```json
{
  "email": "ege@bilkent.edu.tr",
  "password": "mypassword123"
}
```

| Field      | Type   | Required |
| ---------- | ------ | -------- |
| `email`    | string | ✅       |
| `password` | string | ✅       |

**Success response:** `200 OK`

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR...",
  "token_type": "bearer"
}
```

**Error responses:**

| Status | When                  | Body                                          |
| ------ | --------------------- | --------------------------------------------- |
| `401`  | Wrong email/password  | `{ "detail": "Invalid email or password" }`   |
| `403`  | Account deactivated   | `{ "detail": "Account is deactivated" }`      |

---

### 3. `GET /api/v1/auth/me` 🔒

Get the currently logged-in user's profile.

**Headers:** `Authorization: Bearer <token>`

**Success response:** `200 OK`

```json
{
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "email": "ege@bilkent.edu.tr",
  "full_name": "Ege Doe",
  "bilkent_id": "22001234",
  "role": "author",
  "is_active": true
}
```

**Error responses:**

| Status | When                       | Body                                        |
| ------ | -------------------------- | ------------------------------------------- |
| `401`  | No token or invalid token  | `{ "detail": "Invalid or expired token" }`  |

---

### 4. `POST /api/v1/auth/logout` 🔒

Logout (client-side: delete the stored token).

**Headers:** `Authorization: Bearer <token>`

**Success response:** `200 OK`

```json
{
  "detail": "Successfully logged out"
}
```

> **Note:** JWT is stateless. The backend doesn't invalidate the token — the frontend must delete it from localStorage.

---

### 5. `GET /api/v1/health`

Health check — verify the backend is running.

**Success response:** `200 OK`

```json
{
  "status": "ok"
}
```

---

## Frontend Implementation Checklist

For the frontend developer to build auth pages:

### Pages to Create

- [ ] **Login Page** (`/login`)
  - Email + password form
  - Call `POST /api/v1/auth/login`
  - On success → save token to `localStorage` → redirect to dashboard
  - On error → show error message

- [ ] **Register Page** (`/register`)
  - Email, password, full name (optional), bilkent ID (optional), role selector
  - Call `POST /api/v1/auth/register`
  - On success → save token → redirect to dashboard
  - On error → show error message (email taken, validation errors)

- [ ] **Dashboard / Home** (`/`)
  - On load → call `GET /api/v1/auth/me` to verify token
  - If 401 → redirect to `/login`
  - Show user info (name, role)

### Shared Utilities to Build

```js
// src/api.js — reusable fetch wrapper

const API_BASE = "http://localhost:8000/api/v1";

export async function apiRequest(endpoint, options = {}) {
  const token = localStorage.getItem("access_token");

  const response = await fetch(`${API_BASE}${endpoint}`, {
    headers: {
      "Content-Type": "application/json",
      ...(token && { Authorization: `Bearer ${token}` }),
      ...options.headers,
    },
    ...options,
  });

  if (response.status === 401) {
    localStorage.removeItem("access_token");
    window.location.href = "/login";
    return;
  }

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "Something went wrong");
  }

  return data;
}

// Usage examples:
// const token = await apiRequest("/auth/login", {
//   method: "POST",
//   body: JSON.stringify({ email, password }),
// });
//
// const user = await apiRequest("/auth/me");
```

### Auth Guard (protect pages)

```js
// src/auth.js — check if user is logged in

export function isAuthenticated() {
  return !!localStorage.getItem("access_token");
}

export function logout() {
  localStorage.removeItem("access_token");
  window.location.href = "/login";
}

export function getToken() {
  return localStorage.getItem("access_token");
}
```

---

## CORS

The backend already allows requests from `http://localhost:5173` (Vite dev server). No proxy setup needed during development.

## Auto-Generated Docs

The frontend developer can also explore all endpoints interactively at:

**→ http://localhost:8000/docs** (Swagger UI — try requests live)
