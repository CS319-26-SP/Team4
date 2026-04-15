// ---------------------------------------------------------------------------
// api.js — Centralized API client for all backend calls
// ---------------------------------------------------------------------------
const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api/v1";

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
