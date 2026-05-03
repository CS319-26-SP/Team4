// ---------------------------------------------------------------------------
// verify-email.js — Email verification page handler
// ---------------------------------------------------------------------------
import { verifyEmail } from "../services/auth.js";

/**
 * Initialises the email-verification flow for the dedicated
 * `/verify-email` page.
 *
 * Replaces the entire `#app` container (or `document.body` as a fallback)
 * with the verification UI via {@link buildPageHTML}, then reads the
 * `?token=` query parameter from the current URL. If no token is present,
 * an error result is shown immediately. Otherwise, the token is submitted
 * to the backend and {@link showResult} renders the success or failure
 * outcome once the request settles.
 *
 * @returns {void}
 */
export function initVerifyEmailPage() {
  const params = new URLSearchParams(window.location.search);
  const token = params.get("token");

  const container = document.getElementById("app") || document.body;
  container.innerHTML = buildPageHTML();

  if (!token) {
    showResult(
      false,
      "Missing token",
      "No verification token was found in the URL. Please use the link from your email."
    );
    return;
  }

  verifyEmail(token)
    .then(() => {
      showResult(
        true,
        "Email verified!",
        "Your email has been verified successfully. You can now log in to your account."
      );
    })
    .catch((err) => {
      showResult(
        false,
        "Verification failed",
        err.message || "The verification link is invalid or has expired. Please request a new one."
      );
    });
}

// ── UI builders ───────────────────────────────────────────────────────────

/**
 * Generates the static HTML scaffold for the email-verification page.
 *
 * The returned markup contains three mutable elements that
 * {@link showResult} updates once the verification request resolves:
 * - `#verify-icon` — swapped between loading spinner, success tick, and
 *   error cross icons.
 * - `#verify-title` — the heading text.
 * - `#verify-message` — the supporting message paragraph.
 * - `#verify-action` — the "Go to Login" anchor, initially hidden.
 *
 * @returns {string} An HTML string ready to be assigned to `innerHTML`.
 */
function buildPageHTML() {
  return `
    <div class="email-page">
      <div class="email-card">
        <div class="email-brand">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#a78bfa" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>
          </svg>
          <span class="email-brand-text">R2R</span>
        </div>

        <div id="verify-icon" class="email-icon email-icon--loading">
          <svg class="email-spinner" xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 12a9 9 0 1 1-6.219-8.56"/>
          </svg>
        </div>

        <h2 id="verify-title" class="email-title">Verifying your email&hellip;</h2>
        <p id="verify-message" class="email-message">Please wait while we confirm your email address.</p>

        <a id="verify-action" href="/" class="email-btn" style="display:none;">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/>
          </svg>
          Go to Login
        </a>

        <div class="email-note">
          This page will update automatically once verification is complete.
        </div>
      </div>
    </div>`;
}

/**
 * Renders the email-verification outcome to the DOM.
 *
 * Updates the four mutable elements produced by {@link buildPageHTML}:
 * - Replaces the loading-spinner icon with either a green checkmark (success)
 *   or a red cross (failure) and swaps the corresponding CSS modifier class.
 * - Sets the heading and message text.
 * - Makes the "Go to Login" action button visible.
 *
 * @param {boolean} success - `true` if verification succeeded; `false` if
 *   the token was invalid or expired.
 * @param {string}  title   - The heading text to display (e.g.,
 *   `"Email verified!"` or `"Verification failed"`).
 * @param {string}  message - The supporting message shown below the heading.
 * @returns {void}
 */
function showResult(success, title, message) {
  const icon = document.getElementById("verify-icon");
  const heading = document.getElementById("verify-title");
  const msg = document.getElementById("verify-message");
  const action = document.getElementById("verify-action");

  // Swap icon class and content
  icon.className = success ? "email-icon email-icon--success" : "email-icon email-icon--error";

  icon.innerHTML = success
    ? `<svg class="email-result-icon" xmlns="http://www.w3.org/2000/svg" width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`
    : `<svg class="email-result-icon" xmlns="http://www.w3.org/2000/svg" width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;

  heading.textContent = title;
  msg.textContent = message;
  action.style.display = "inline-flex";
}
