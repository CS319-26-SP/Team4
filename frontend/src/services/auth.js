// ---------------------------------------------------------------------------
// auth.js — Real backend auth client + token helpers
// ---------------------------------------------------------------------------
import { apiRequest } from "./api.js";

/**
 * Retrieves the stored JWT access token from localStorage.
 *
 * @returns {string|null} The access token string, or null if not set.
 */
export function getToken() {
  return localStorage.getItem("access_token");
}

/**
 * Persists a JWT access token to localStorage under the key "access_token".
 *
 * @param {string} token - The JWT bearer token to store.
 * @returns {void}
 */
export function saveToken(token) {
  localStorage.setItem("access_token", token);
}

/**
 * Clears all session-related keys from localStorage, effectively logging the
 * user out on the client side.
 *
 * Removes: access_token, r2r_user_id, selected_lab, active_lab_id,
 * active_lab_name, active_lab_is_director, active_lab_member_type,
 * mock_user_id.
 *
 * @returns {void}
 */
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

/**
 * Checks whether any access token (real or mock) is currently stored,
 * indicating the user has an active session.
 *
 * @returns {boolean} True if an access token exists in localStorage.
 */
export function isAuthenticated() {
  return !!getToken();
}

/**
 * Checks whether the stored token is a genuine backend-issued JWT, as opposed
 * to a mock token used during development (which starts with "mock.").
 *
 * @returns {boolean} True if a token exists and does not start with "mock.".
 */
export function hasRealToken() {
  const t = getToken();
  return !!t && !t.startsWith("mock.");
}

// ── Real backend calls ────────────────────────────────────────────────────

/**
 * Authenticates the user against the backend, stores the returned JWT, and
 * saves the user's ID to localStorage.
 *
 * @async
 * @param {Object} credentials - Login credentials.
 * @param {string} credentials.email - The user's email address.
 * @param {string} credentials.password - The user's plain-text password.
 * @returns {Promise<Object>} The authenticated user profile object embedded in
 *   the login response.
 * @throws {Error} If authentication fails or the network request errors.
 */
export async function login({ email, password }) {
  const data = await apiRequest("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  saveToken(data.access_token);
  if (data.user?.user_id) localStorage.setItem("r2r_user_id", data.user.user_id);
  return data.user;
}

/**
 * Registers a new author/researcher account. The account requires email
 * verification before it can be used to log in.
 *
 * @async
 * @param {Object} payload - Registration details.
 * @param {string} payload.email - The user's email address.
 * @param {string} payload.password - The desired password.
 * @param {string} payload.full_name - The user's display name.
 * @returns {Promise<Object>} Response object containing a "detail" message
 *   instructing the user to verify their email.
 * @throws {Error} If the email is already taken or the request fails.
 */
export async function registerAuthor({ email, password, full_name }) {
  const data = await apiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name }),
  });
  return data;
}

/**
 * Registers a new lab coordinator (director) account. The account requires
 * email verification before it can be used to log in.
 *
 * @async
 * @param {Object} payload - Registration payload forwarded directly to the API.
 * @param {string} payload.email - The coordinator's email address.
 * @param {string} payload.password - The desired password.
 * @param {string} payload.full_name - The coordinator's display name.
 * @param {string} payload.lab_name - The name of the lab to create.
 * @returns {Promise<Object>} Response object containing a "detail" message
 *   instructing the user to verify their email.
 * @throws {Error} If the email or lab name is already in use, or the request
 *   fails.
 */
export async function registerCoordinator(payload) {
  const data = await apiRequest("/auth/register-coordinator", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data;
}

/**
 * Verifies a user's email address using the one-time token sent in the
 * verification email.
 *
 * @async
 * @param {string} token - The email verification token from the link query
 *   parameter.
 * @returns {Promise<Object>} Response object confirming successful verification.
 * @throws {Error} If the token is invalid, expired, or the request fails.
 */
export async function verifyEmail(token) {
  return apiRequest("/auth/verify-email", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

/**
 * Requests that the backend resend the verification email for the given
 * address.
 *
 * @async
 * @param {string} email - The email address to resend the verification link to.
 * @returns {Promise<Object>} Response object with a confirmation message.
 * @throws {Error} If the email is not found or the request fails.
 */
export async function resendVerification(email) {
  return apiRequest("/auth/resend-verification", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

/**
 * Fetches the currently authenticated user's profile along with their lab
 * memberships.
 *
 * @async
 * @returns {Promise<Object>} The user profile object, including a "labs" array
 *   of the user's lab memberships.
 * @throws {Error} If the request fails or the session is invalid.
 */
export async function fetchMe() {
  return apiRequest("/auth/me");
}

/**
 * Sends a password-reset link to the specified email address.
 *
 * @async
 * @param {string} email - The email address associated with the account.
 * @returns {Promise<Object>} Response object with a confirmation message.
 * @throws {Error} If the email is not found or the request fails.
 */
export async function forgotPassword(email) {
  return apiRequest("/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

/**
 * Sets a new password for the user identified by the given reset token.
 *
 * @async
 * @param {string} token - The password-reset token from the reset email link.
 * @param {string} new_password - The new plain-text password to set.
 * @returns {Promise<Object>} Response object confirming the password was reset.
 * @throws {Error} If the token is invalid or expired, or the request fails.
 */
export async function resetPassword(token, new_password) {
  return apiRequest("/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, new_password }),
  });
}
