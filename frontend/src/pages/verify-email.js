// ---------------------------------------------------------------------------
// verify-email.js — Email verification page handler
// ---------------------------------------------------------------------------
import { verifyEmail } from "../services/auth.js";

/**
 * Initialise the email-verification flow.
 * Reads `?token=...` from the URL, calls the backend, and displays the result.
 */
export function initVerifyEmailPage() {
  const params = new URLSearchParams(window.location.search);
  const token  = params.get("token");

  // Build the verification UI
  const container = document.getElementById("app") || document.body;
  container.innerHTML = `
    <div id="verify-page" style="min-height:100vh;display:flex;align-items:center;justify-content:center;background:var(--bg-primary,#f4f4f5);padding:24px;">
      <div style="max-width:440px;width:100%;text-align:center;">
        <div id="verify-icon" style="width:72px;height:72px;margin:0 auto 24px;background:linear-gradient(135deg,#6366f1,#8b5cf6);border-radius:50%;display:flex;align-items:center;justify-content:center;">
          <svg id="verify-spinner" xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="animation:spin 1s linear infinite;">
            <path d="M21 12a9 9 0 1 1-6.219-8.56"/>
          </svg>
        </div>
        <h2 id="verify-title" style="margin:0 0 8px;font-size:24px;font-weight:700;color:var(--text-primary,#18181b);">Verifying your email…</h2>
        <p id="verify-message" style="margin:0 0 24px;font-size:15px;color:var(--text-secondary,#52525b);line-height:1.6;">Please wait while we confirm your email address.</p>
        <a id="verify-action" href="/" style="display:none;inline-block;padding:12px 28px;background:#6366f1;color:#fff;border-radius:8px;font-size:14px;font-weight:600;text-decoration:none;">Go to Login</a>
      </div>
    </div>
    <style>@keyframes spin{from{transform:rotate(0deg)}to{transform:rotate(360deg)}}</style>
  `;

  if (!token) {
    showResult(false, "Missing token", "No verification token found in the URL. Please use the link from your email.");
    return;
  }

  // Call the backend
  verifyEmail(token)
    .then(() => {
      showResult(true, "Email verified!", "Your email has been verified successfully. You can now log in to your account.");
    })
    .catch((err) => {
      showResult(false, "Verification failed", err.message || "The verification link is invalid or has expired.");
    });
}

function showResult(success, title, message) {
  const icon    = document.getElementById("verify-icon");
  const heading = document.getElementById("verify-title");
  const msg     = document.getElementById("verify-message");
  const action  = document.getElementById("verify-action");

  if (success) {
    icon.style.background = "linear-gradient(135deg,#22c55e,#16a34a)";
    icon.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
  } else {
    icon.style.background = "linear-gradient(135deg,#ef4444,#dc2626)";
    icon.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;
  }

  heading.textContent = title;
  msg.textContent     = message;
  action.style.display = "inline-block";
}
