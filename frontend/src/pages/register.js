// ---------------------------------------------------------------------------
// register.js — Register form handler
// ---------------------------------------------------------------------------
import { registerAuthor, registerCoordinator, resendVerification } from "../services/auth.js";
import { showError, showSuccess, hideMessages } from "../components/banner.js";

/**
 * Show the "check your email" verification screen
 */
function showVerificationScreen(email) {
  const page = document.getElementById("auth-page");
  if (!page) return;

  page.innerHTML = `
    <div style="min-height:100vh;display:flex;align-items:center;justify-content:center;background:var(--bg-primary);padding:24px;">
      <div style="max-width:440px;width:100%;text-align:center;">
        <div style="width:72px;height:72px;margin:0 auto 24px;background:linear-gradient(135deg,#6366f1,#8b5cf6);border-radius:50%;display:flex;align-items:center;justify-content:center;">
          <svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>
          </svg>
        </div>
        <h2 style="margin:0 0 8px;font-size:24px;font-weight:700;color:var(--text-primary);">Check your email</h2>
        <p style="margin:0 0 24px;font-size:15px;color:var(--text-secondary);line-height:1.6;">
          We've sent a verification link to<br/>
          <strong style="color:var(--text-primary);">${email}</strong><br/>
          Click the link in the email to verify your account.
        </p>
        <div id="verify-banner" style="display:none;margin-bottom:16px;padding:12px;border-radius:8px;font-size:14px;"></div>
        <button id="resend-btn" style="display:inline-block;padding:12px 28px;background:var(--bg-tertiary);color:var(--text-primary);border:1px solid var(--border-primary);border-radius:8px;font-size:14px;font-weight:500;cursor:pointer;transition:all .15s;">
          Resend verification email
        </button>
        <p style="margin:20px 0 0;font-size:13px;color:var(--text-tertiary);">
          Already verified? <a href="#" id="go-login-link" style="color:#6366f1;text-decoration:none;font-weight:500;">Log in</a>
        </p>
      </div>
    </div>
  `;

  const resendBtn = document.getElementById("resend-btn");
  const banner = document.getElementById("verify-banner");

  resendBtn.addEventListener("click", async () => {
    resendBtn.disabled = true;
    resendBtn.textContent = "Sending…";
    try {
      await resendVerification(email);
      banner.style.display = "block";
      banner.style.background = "#ecfdf5";
      banner.style.color = "#065f46";
      banner.textContent = "Verification email resent! Check your inbox.";
    } catch (err) {
      banner.style.display = "block";
      banner.style.background = "#fef2f2";
      banner.style.color = "#991b1b";
      banner.textContent = err.message;
    } finally {
      resendBtn.disabled = false;
      resendBtn.textContent = "Resend verification email";
    }
  });

  const loginLink = document.getElementById("go-login-link");
  if (loginLink) {
    loginLink.addEventListener("click", (e) => {
      e.preventDefault();
      window.location.hash = "";
      window.location.reload();
    });
  }
}

/**
 * @param {Function} onRegisterSuccess  callback after successful registration
 */
export function initRegisterForm(onRegisterSuccess) {
  const form = document.getElementById("register-form");
  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMessages();

    const authMode = document.getElementById("auth-page")?.dataset.authMode || "reviewer";
    const btn = document.getElementById("register-btn");

    const full_name = document.getElementById("reg-name").value.trim();
    const email     = document.getElementById("reg-email").value.trim();
    const password  = document.getElementById("reg-password").value;
    const confirm   = document.getElementById("reg-confirm-password").value;

    if (!full_name || !email || !password || !confirm) {
      showError("Please fill in all required fields");
      return;
    }
    if (password.length < 8) {
      showError("Password must be at least 8 characters");
      return;
    }
    if (password !== confirm) {
      showError("Passwords do not match");
      return;
    }

    // ─── Coordinator branch ─────────────────────────────────────────────
    if (authMode === "coordinator") {
      const title      = document.getElementById("reg-title")?.value;
      const uni        = document.getElementById("reg-uni")?.value.trim();
      const department = document.getElementById("reg-coord-department")?.value.trim();
      const labName    = document.getElementById("reg-lab-name")?.value.trim();
      const area       = document.getElementById("reg-area")?.value.trim();
      const team       = document.getElementById("reg-team")?.value;

      if (!title || !uni || !department || !labName || !area || !team) {
        showError("Please fill in all lab details");
        return;
      }

      setLoading(btn, true);
      try {
        const website = document.getElementById("reg-website")?.value.trim() || null;
        const notes   = document.getElementById("reg-notes")?.value.trim() || null;
        await registerCoordinator({
          full_name, email, password,
          title, university: uni, department,
          lab_name: labName, research_area: area, team_size: team,
          website, notes,
        });
        showVerificationScreen(email);
      } catch (err) {
        showError(err.message);
      } finally {
        setLoading(btn, false);
      }
      return;
    }

    // ─── Reviewer / Author branch ───────────────────────────────────────
    setLoading(btn, true);
    try {
      await registerAuthor({ full_name, email, password });
      showVerificationScreen(email);
    } catch (err) {
      showError(err.message);
    } finally {
      setLoading(btn, false);
    }
  });
}

function setLoading(btn, loading) {
  if (!btn) return;
  btn.disabled = loading;
  const text    = btn.querySelector(".btn-text");
  const icon    = btn.querySelector(".btn-arrow") || btn.querySelector(".btn-icon");
  const spinner = btn.querySelector(".btn-spinner");
  if (text)    text.style.opacity = loading ? "0" : "1";
  if (icon)    icon.classList.toggle("hidden", loading);
  if (spinner) spinner.classList.toggle("hidden", !loading);
}
