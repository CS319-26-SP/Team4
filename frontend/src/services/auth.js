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
  localStorage.removeItem("r2r_user_id");
  localStorage.removeItem("selected_lab");
  localStorage.removeItem("active_lab_id");
  localStorage.removeItem("active_lab_name");
  localStorage.removeItem("active_lab_is_director");
  localStorage.removeItem("active_lab_member_type");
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
  if (data.user?.user_id) localStorage.setItem("r2r_user_id", data.user.user_id);
  return data.user;
}

/** POST /auth/register → returns { detail } message (needs email verification). */
export async function registerAuthor({ email, password, full_name }) {
  const data = await apiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name }),
  });
  return data;
}

/** POST /auth/register-coordinator → returns { detail } message (needs email verification). */
export async function registerCoordinator(payload) {
  const data = await apiRequest("/auth/register-coordinator", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data;
}

/** POST /auth/verify-email → verify the email using the token. */
export async function verifyEmail(token) {
  return apiRequest("/auth/verify-email", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

/** POST /auth/resend-verification → resend verification email. */
export async function resendVerification(email) {
  return apiRequest("/auth/resend-verification", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

/** GET /auth/me — refresh the current user's profile + labs[]. */
export async function fetchMe() {
  return apiRequest("/auth/me");
}

/** POST /auth/forgot-password — send reset link to email. */
export async function forgotPassword(email) {
  return apiRequest("/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

/** POST /auth/reset-password — set new password using reset token. */
export async function resetPassword(token, new_password) {
  return apiRequest("/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, new_password }),
  });
}
