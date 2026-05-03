// ---------------------------------------------------------------------------
// admin-api.js — Admin-only API client.
//
// Uses its own token stored under "admin_token" in sessionStorage so it dies
// on tab close and can't collide with the regular user JWT in localStorage.
// ---------------------------------------------------------------------------
const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "admin_token";

export function getAdminToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}
export function saveAdminToken(token) {
  sessionStorage.setItem(TOKEN_KEY, token);
}
export function clearAdminToken() {
  sessionStorage.removeItem(TOKEN_KEY);
}
export function isAdminAuthenticated() {
  return !!getAdminToken();
}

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

export async function adminLogin(password) {
  const data = await adminRequest("/admin/login", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
  saveAdminToken(data.access_token);
  return data;
}

export async function fetchLabRequests(statusFilter = "pending") {
  const qs = statusFilter ? `?status_filter=${encodeURIComponent(statusFilter)}` : "";
  return adminRequest(`/admin/lab-requests${qs}`);
}

export async function approveLabRequest(requestId) {
  return adminRequest(`/admin/lab-requests/${requestId}/approve`, { method: "POST" });
}

export async function declineLabRequest(requestId, reason) {
  return adminRequest(`/admin/lab-requests/${requestId}/decline`, {
    method: "POST",
    body: JSON.stringify({ reason: reason || null }),
  });
}

export async function fetchAllLabs() {
  return adminRequest("/admin/labs");
}

export async function deleteLab(labId) {
  return adminRequest(`/admin/labs/${labId}`, { method: "DELETE" });
}
