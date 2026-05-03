// ---------------------------------------------------------------------------
// forgot-password.js — Forgot password + reset password page logic
// ---------------------------------------------------------------------------
import { forgotPassword, resetPassword } from "../services/auth.js";

let _forgotCtrl = null;
let _resetCtrl = null;

// ── Forgot Password ─────────────────────────────────────────────────────────

/**
 * Initialises the "forgot password" form, wiring up the submit handler and
 * the back-navigation button.
 *
 * Uses an `AbortController` to remove event listeners if the function is
 * called again (e.g., when the user navigates away and returns), preventing
 * duplicate handler registrations. The backend intentionally returns a
 * success response regardless of whether the email exists, so the UI always
 * shows the success message to avoid account enumeration.
 *
 * @param {object}        options          - Configuration object.
 * @param {Function}      [options.onBack] - Optional callback invoked when
 *   the user clicks the back button.
 * @returns {void}
 */
export function initForgotPasswordPage({ onBack }) {
  _forgotCtrl?.abort();
  _forgotCtrl = new AbortController();
  const { signal } = _forgotCtrl;

  const form = document.getElementById("forgot-pw-form");
  const alert = document.getElementById("forgot-pw-alert");
  const backBtn = document.getElementById("forgot-pw-back");

  if (!form) return;

  backBtn?.addEventListener("click", () => onBack?.(), { signal });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    _clearAlert(alert);

    const email = document.getElementById("forgot-pw-email")?.value.trim();
    if (!email) {
      _showAlert(alert, "Please enter your email address.", "error");
      return;
    }

    const btn = form.querySelector("button[type=submit]");
    _setLoading(btn, true);

    try {
      await forgotPassword(email);
      // Always show success — backend never reveals if email exists
      _showAlert(
        alert,
        "If an account with that email exists, a reset link is on its way. Check your inbox.",
        "success"
      );
      form.reset();
    } catch {
      _showAlert(alert, "Something went wrong. Please try again.", "error");
    } finally {
      _setLoading(btn, false);
    }
  }, { signal });
}

// ── Reset Password ──────────────────────────────────────────────────────────

/**
 * Initialises the "reset password" form for the token-bearing reset URL.
 *
 * Uses an `AbortController` to remove event listeners if the function is
 * called again, preventing duplicate handler registrations. Validates that
 * the new password is at least 8 characters and that both password fields
 * match before submitting. On success, displays a confirmation alert and
 * calls the `onSuccess` callback after a short delay so the user can read
 * the message before being redirected.
 *
 * @param {object}   options             - Configuration object.
 * @param {string}   options.token       - The password-reset token parsed
 *   from the URL query string.
 * @param {Function} [options.onSuccess] - Optional callback invoked after
 *   the password has been successfully reset, typically used to redirect
 *   the user back to the login page.
 * @returns {void}
 */
export function initResetPasswordPage({ token, onSuccess }) {
  _resetCtrl?.abort();
  _resetCtrl = new AbortController();
  const { signal } = _resetCtrl;

  const form = document.getElementById("reset-pw-form");
  const alert = document.getElementById("reset-pw-alert");

  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    _clearAlert(alert);

    const newPw = document.getElementById("reset-pw-new")?.value;
    const confirm = document.getElementById("reset-pw-confirm")?.value;

    if (!newPw || newPw.length < 8) {
      _showAlert(alert, "Password must be at least 8 characters.", "error");
      return;
    }
    if (newPw !== confirm) {
      _showAlert(alert, "Passwords do not match.", "error");
      return;
    }

    const btn = form.querySelector("button[type=submit]");
    _setLoading(btn, true);

    try {
      await resetPassword(token, newPw);
      _showAlert(alert, "Password updated! Redirecting to login…", "success");
      form.reset();
      setTimeout(() => onSuccess?.(), 1800);
    } catch (err) {
      _showAlert(
        alert,
        err.message || "Invalid or expired link. Please request a new one.",
        "error"
      );
    } finally {
      _setLoading(btn, false);
    }
  }, { signal });
}

// ── Helpers ─────────────────────────────────────────────────────────────────

/**
 * Displays an inline alert message inside the given element.
 *
 * Sets the element's text content and swaps its CSS class to one of the
 * predefined alert variants (`auth-success`, `auth-error`, etc.) so the
 * correct colour and icon are applied via CSS.
 *
 * @param {HTMLElement|null} el   - The alert container element. A `null`
 *   value is silently ignored.
 * @param {string}           msg  - The human-readable message to display.
 * @param {"success"|"error"}type - The alert variant; appended to the
 *   `auth-` CSS class prefix.
 * @returns {void}
 */
function _showAlert(el, msg, type) {
  if (!el) return;
  el.textContent = msg;
  el.className = `auth-${type}`;
}

/**
 * Hides the inline alert element by clearing its text and restoring the
 * `hidden` CSS class.
 *
 * @param {HTMLElement|null} el - The alert container element to clear. A
 *   `null` value is silently ignored.
 * @returns {void}
 */
function _clearAlert(el) {
  if (!el) return;
  el.textContent = "";
  el.className = "hidden";
}

/**
 * Toggles a form submit button into a loading state while an async request
 * is in flight, preventing duplicate submissions.
 *
 * Hides the `.btn-text` label (via `opacity`) and the `.btn-arrow` element,
 * and reveals the `.btn-spinner` element while loading. All changes are
 * reversed when `loading` is `false`.
 *
 * @param {HTMLButtonElement|null} btn - The submit button element to update.
 *   A `null` value is silently ignored.
 * @param {boolean} loading - `true` to enter the loading state; `false` to
 *   restore the button to its interactive state.
 * @returns {void}
 */
function _setLoading(btn, loading) {
  if (!btn) return;
  btn.disabled = loading;
  const text = btn.querySelector(".btn-text");
  const spinner = btn.querySelector(".btn-spinner");
  const arrow = btn.querySelector(".btn-arrow");
  if (text) text.style.opacity = loading ? "0" : "1";
  if (spinner) spinner.classList.toggle("hidden", !loading);
  if (arrow) arrow.classList.toggle("hidden", loading);
}
