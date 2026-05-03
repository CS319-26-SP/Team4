// ---------------------------------------------------------------------------
// banner.js — Error / Success message banners
// ---------------------------------------------------------------------------

/**
 * Returns the auth error banner DOM element, or null if not present.
 *
 * @returns {HTMLElement|null} The element with id "auth-error".
 */
const errorEl = () => document.getElementById("auth-error");

/**
 * Returns the auth success banner DOM element, or null if not present.
 *
 * @returns {HTMLElement|null} The element with id "auth-success".
 */
const successEl = () => document.getElementById("auth-success");

/**
 * Displays an error message in the auth error banner and hides the success banner.
 *
 * @param {string} msg - The error message text to display.
 * @returns {void}
 */
export function showError(msg) {
  const el = errorEl();
  if (el) {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
  const s = successEl();
  if (s) s.classList.add("hidden");
}

/**
 * Displays a success message in the auth success banner and hides the error banner.
 *
 * @param {string} msg - The success message text to display.
 * @returns {void}
 */
export function showSuccess(msg) {
  const el = successEl();
  if (el) {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
  const e = errorEl();
  if (e) e.classList.add("hidden");
}

/**
 * Hides both the error and success auth banners.
 *
 * @returns {void}
 */
export function hideMessages() {
  errorEl()?.classList.add("hidden");
  successEl()?.classList.add("hidden");
}
