// ---------------------------------------------------------------------------
// check-email.js — "Check your email" screen shown after registration
// ---------------------------------------------------------------------------
import { resendVerification } from "../services/auth.js";

/**
 * Replaces the `#auth-page` content with a "check your email" confirmation
 * screen shown immediately after registration.
 *
 * Injects the full HTML for the screen, then wires up two interactive
 * elements:
 * - A "Resend verification email" button that calls the resend API and
 *   displays a success or error banner inline.
 * - A "Log in" link that clears the URL hash and reloads the page to return
 *   to the login form.
 *
 * @param {string} email - The email address the user registered with;
 *   displayed prominently in the confirmation message.
 * @returns {void}
 */
export function showCheckEmailScreen(email) {
  const page = document.getElementById("auth-page");
  if (!page) return;

  page.innerHTML = `
    <div class="email-page">
      <div class="email-card">
        <div class="email-brand">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#a78bfa" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>
          </svg>
          <span class="email-brand-text">R2R</span>
        </div>

        <div class="email-icon email-icon--mail">
          <svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect width="20" height="16" x="2" y="4" rx="2"/>
            <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>
          </svg>
        </div>

        <h2 class="email-title">Check your email</h2>
        <p class="email-message">
          We've sent a verification link to<br/>
          <span class="email-highlight">${email}</span><br/>
          Click the link in the email to verify your account.
        </p>

        <div id="check-email-banner" class="email-banner"></div>

        <button id="resend-btn" class="email-btn email-btn--secondary" type="button">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>
          </svg>
          Resend verification email
        </button>

        <div class="email-note">
          The verification link expires in 24 hours. Make sure to check your spam folder if you don't see it.
        </div>

        <p class="email-footer">
          Already verified? <a href="#" id="go-login-link" class="email-link">Log in</a>
        </p>
      </div>
    </div>`;

  // ── Resend button handler ───────────────────────────────────────────
  const resendBtn = document.getElementById("resend-btn");
  const banner = document.getElementById("check-email-banner");

  resendBtn.addEventListener("click", async () => {
    resendBtn.disabled = true;
    resendBtn.textContent = "Sending\u2026";

    try {
      await resendVerification(email);
      banner.className = "email-banner email-banner--success";
      banner.textContent = "Verification email resent! Check your inbox.";
    } catch (err) {
      banner.className = "email-banner email-banner--error";
      banner.textContent = err.message || "Failed to resend. Please try again.";
    } finally {
      resendBtn.disabled = false;
      resendBtn.innerHTML = `
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>
        </svg>
        Resend verification email`;
    }
  });

  // ── Login link handler ──────────────────────────────────────────────
  document.getElementById("go-login-link")?.addEventListener("click", (e) => {
    e.preventDefault();
    window.location.hash = "";
    window.location.reload();
  });
}
