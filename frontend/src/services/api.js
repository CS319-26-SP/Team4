// ---------------------------------------------------------------------------
// api.js — Centralized API client for all backend calls
// ---------------------------------------------------------------------------
const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api/v1";

// Keys cleared when the backend tells us the session is gone (401).
// Kept in sync with auth.js#clearToken — duplicated here to avoid an
// import cycle (auth.js depends on this module).
const SESSION_KEYS = [
  "access_token",
  "r2r_user_id",
  "selected_lab",
  "active_lab_id",
  "active_lab_name",
  "active_lab_is_director",
  "active_lab_member_type",
  "mock_user_id",
];

function _handleSessionExpired() {
  SESSION_KEYS.forEach((k) => localStorage.removeItem(k));
  if (!window.location.hash.startsWith("#/login")) {
    window.location.hash = "#/login";
  }
}

/**
 * Make a JSON request to the backend.
 * Automatically attaches the JWT bearer token if one exists.
 *
 * @param {string}      endpoint  e.g. "/auth/login"
 * @param {RequestInit}  options   fetch options
 * @returns {Promise<any>}
 */
export async function apiRequest(endpoint, options = {}) {
  const token = localStorage.getItem("access_token");
  const activeLabId = localStorage.getItem("active_lab_id");

  const headers = {
    "Content-Type": "application/json",
    ...(token && { Authorization: `Bearer ${token}` }),
    ...(activeLabId && { "X-Lab-Id": activeLabId }),
    ...options.headers,
  };

  const response = await fetch(`${API_BASE}${endpoint}`, { ...options, headers });
  const contentType = response.headers.get("content-type") || "";

  // 401 from the backend means the JWT is invalid or expired. Drop the
  // session locally and bounce to the login screen so the user can recover
  // without a manual page reload.
  if (response.status === 401 && token) {
    _handleSessionExpired();
    throw new Error("Your session has expired. Please log in again.");
  }

  // 204 No Content (DELETE, reset) — nothing to parse
  if (response.status === 204) {
    return {};
  }

  if (!contentType.includes("application/json")) {
    if (!response.ok) throw new Error("Something went wrong");
    return {};
  }

  const data = await response.json();

  if (!response.ok) {
    if (Array.isArray(data.detail)) {
      throw new Error(data.detail.map((d) => d.msg).join(". ") || "Validation error");
    }
    throw new Error(data.detail || `Error ${response.status}`);
  }

  return data;
}
