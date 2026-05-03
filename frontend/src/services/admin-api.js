// ---------------------------------------------------------------------------
// admin-api.js — Admin-only API client.
//
// Uses its own token stored under "admin_token" in sessionStorage so it dies
// on tab close and can't collide with the regular user JWT in localStorage.
// ---------------------------------------------------------------------------
const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "admin_token";

/**
 * Retrieves the admin JWT token from sessionStorage under the "admin_token" key.
 *
 * @returns {string|null} The admin token string, or null if not set.
 */
export function getAdminToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

/**
 * Persists an admin JWT token to sessionStorage so it is cleared automatically
 * on tab close and cannot leak into the regular user-facing localStorage.
 *
 * @param {string} token - The admin bearer token to store.
 * @returns {void}
 */
export function saveAdminToken(token) {
  sessionStorage.setItem(TOKEN_KEY, token);
}

/**
 * Removes the admin token from sessionStorage, ending the admin session on
 * the client side.
 *
 * @returns {void}
 */
export function clearAdminToken() {
  sessionStorage.removeItem(TOKEN_KEY);
}

/**
 * Checks whether an admin token is currently stored in sessionStorage.
 *
 * @returns {boolean} True if an admin token exists.
 */
export function isAdminAuthenticated() {
  return !!getAdminToken();
}

/**
 * Makes an authenticated JSON request to an admin-only backend endpoint.
 *
 * Attaches the admin bearer token from sessionStorage if present and parses
 * the JSON response. On a 401 response, clears the stored admin token so the
 * caller is forced to re-authenticate. Validation errors with an array
 * "detail" field are flattened into a single readable error message.
 *
 * @async
 * @param {string} endpoint - API path relative to the base URL, e.g. "/admin/login".
 * @param {RequestInit} [options={}] - Optional fetch options (method, body, headers).
 * @returns {Promise<any>} Parsed JSON body, or an empty object for non-JSON
 *   successful responses.
 * @throws {Error} If the response status indicates an error.
 */
async function adminRequest(endpoint, options = {}) {
  const token = getAdminToken();
  const headers = {
    "Content-Type": "application/json",
    ...(token && { Authorization: `Bearer ${token}` }),
    ...options.headers,
  };
  const response = await fetch(`${API_BASE}${endpoint}`, { ...options, headers });
  const ct = response.headers.get("content-type") || "";
  if (!ct.includes("application/json")) {
    if (!response.ok) throw new Error("Something went wrong");
    return {};
  }
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 401) clearAdminToken();
    if (Array.isArray(data.detail)) {
      throw new Error(data.detail.map((d) => d.msg).join(". ") || "Validation error");
    }
    throw new Error(data.detail || `Error ${response.status}`);
  }
  return data;
}

/**
 * Authenticates the admin operator with the shared admin password and stores
 * the returned JWT in sessionStorage for subsequent admin requests.
 *
 * Hits POST /admin/login.
 *
 * @async
 * @param {string} password - The admin master password.
 * @returns {Promise<Object>} The login response object containing the
 *   access_token field.
 * @throws {Error} If the password is incorrect or the request fails.
 */
export async function adminLogin(password) {
  const data = await adminRequest("/admin/login", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
  saveAdminToken(data.access_token);
  return data;
}

/**
 * Fetches lab creation requests, optionally filtered by status.
 *
 * Hits GET /admin/lab-requests with an optional status_filter query parameter
 * (defaults to "pending").
 *
 * @async
 * @param {string} [statusFilter="pending"] - One of "pending", "approved",
 *   "declined", or empty string for no filter.
 * @returns {Promise<Array<Object>>} Array of lab request objects.
 * @throws {Error} If the request fails or the admin session is invalid.
 */
export async function fetchLabRequests(statusFilter = "pending") {
  const qs = statusFilter ? `?status_filter=${encodeURIComponent(statusFilter)}` : "";
  return adminRequest(`/admin/lab-requests${qs}`);
}

/**
 * Approves a pending lab creation request, which provisions the lab and
 * promotes the requesting user to its director.
 *
 * Hits POST /admin/lab-requests/{requestId}/approve.
 *
 * @async
 * @param {string} requestId - UUID of the lab request to approve.
 * @returns {Promise<Object>} The updated lab request object.
 * @throws {Error} If the request fails or the admin session is invalid.
 */
export async function approveLabRequest(requestId) {
  return adminRequest(`/admin/lab-requests/${requestId}/approve`, { method: "POST" });
}

/**
 * Declines a pending lab creation request with an optional reason that is
 * surfaced back to the requesting user.
 *
 * Hits POST /admin/lab-requests/{requestId}/decline.
 *
 * @async
 * @param {string} requestId - UUID of the lab request to decline.
 * @param {string} [reason] - Optional human-readable reason for declining.
 * @returns {Promise<Object>} The updated lab request object.
 * @throws {Error} If the request fails or the admin session is invalid.
 */
export async function declineLabRequest(requestId, reason) {
  return adminRequest(`/admin/lab-requests/${requestId}/decline`, {
    method: "POST",
    body: JSON.stringify({ reason: reason || null }),
  });
}

/**
 * Fetches every lab in the system for the admin dashboard table.
 *
 * Hits GET /admin/labs.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of lab summary objects, each with
 *   director and member-count metadata.
 * @throws {Error} If the request fails or the admin session is invalid.
 */
export async function fetchAllLabs() {
  return adminRequest("/admin/labs");
}

/**
 * Permanently deletes a lab and all of its dependent data (members, papers,
 * assignments, etc.) by id. This action cannot be undone.
 *
 * Hits DELETE /admin/labs/{labId}.
 *
 * @async
 * @param {string} labId - UUID of the lab to delete.
 * @returns {Promise<Object>} An empty object on success (HTTP 204) or the
 *   parsed response body otherwise.
 * @throws {Error} If the request fails or the admin session is invalid.
 */
export async function deleteLab(labId) {
  return adminRequest(`/admin/labs/${labId}`, { method: "DELETE" });
}
