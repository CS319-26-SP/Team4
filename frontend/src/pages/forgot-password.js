// ---------------------------------------------------------------------------
// forgot-password.js — Forgot password + reset password page logic
// ---------------------------------------------------------------------------
import { forgotPassword, resetPassword } from "../services/auth.js";

let _forgotCtrl = null;
let _resetCtrl = null;

// ── Forgot Password ─────────────────────────────────────────────────────────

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

function _showAlert(el, msg, type) {
  if (!el) return;
  el.textContent = msg;
  el.className = `auth-${type}`;
}
function _clearAlert(el) {
  if (!el) return;
  el.textContent = "";
  el.className = "hidden";
}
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
