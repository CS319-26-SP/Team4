// ---------------------------------------------------------------------------
// auth.js — Real backend auth client + token helpers
// ---------------------------------------------------------------------------
import { apiRequest } from "./api.js";

export function getToken() {
  return localStorage.getItem("access_token");
}

export function saveToken(token) {
  localStorage.setItem("access_token", token);
}

export function clearToken() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("selected_lab");
  localStorage.removeItem("active_lab_id");
  localStorage.removeItem("active_lab_name");
  localStorage.removeItem("active_lab_is_director");
  localStorage.removeItem("mock_user_id");
}

export function isAuthenticated() {
  return !!getToken();
}

/** A real (non-mock) backend JWT was stored. */
export function hasRealToken() {
  const t = getToken();
  return !!t && !t.startsWith("mock.");
}

// ── Real backend calls ────────────────────────────────────────────────────

/** POST /auth/login → stores access_token, returns embedded user. */
export async function login({ email, password }) {
  const data = await apiRequest("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  saveToken(data.access_token);
  return data.user;
}

/** POST /auth/register → stores access_token, returns embedded user. */
export async function registerAuthor({ email, password, full_name, bilkent_id }) {
  const data = await apiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name, bilkent_id }),
  });
  saveToken(data.access_token);
  return data.user;
}

/** POST /auth/register-coordinator → creates user + lab, stores token. */
export async function registerCoordinator(payload) {
  const data = await apiRequest("/auth/register-coordinator", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  saveToken(data.access_token);
  return data.user;
}

/** GET /auth/me — refresh the current user's profile + labs[]. */
export async function fetchMe() {
  return apiRequest("/auth/me");
}
