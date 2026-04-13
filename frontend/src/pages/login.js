// ---------------------------------------------------------------------------
// login.js — Login form handler
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { saveToken } from "../services/auth.js";
import { showError, showSuccess, hideMessages } from "../components/banner.js";

/**
 * @param {Function} onLoginSuccess  callback after successful login
 */
export function initLoginForm(onLoginSuccess) {
  const form = document.getElementById("login-form");
  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMessages();

    const email    = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    const remember = document.getElementById("login-remember")?.checked || false;
    // The auth mode set by the welcome CTA decides which dashboard opens.
    // Final role will come from the backend (/auth/me) once it returns it.
    const authMode = document.getElementById("auth-page")?.dataset.authMode || "reviewer";
    const uiRole   = authMode === "coordinator" ? "lab_coordinator" : "researcher";

    if (!email || !password) {
      showError("Please fill in all fields");
      return;
    }

    const btn = document.getElementById("login-btn");
    setLoading(btn, true);

    try {
      const data = await apiRequest("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });

      saveToken(data.access_token);
      localStorage.setItem("ui_role", uiRole);
      localStorage.setItem("remember_me", remember ? "1" : "0");
      showSuccess("Login successful! Redirecting…");

      setTimeout(() => onLoginSuccess(), 600);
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
  const arrow   = btn.querySelector(".btn-arrow") || btn.querySelector(".btn-icon");
  const spinner = btn.querySelector(".btn-spinner");
  if (text)    text.style.opacity = loading ? "0" : "1";
  if (arrow)   arrow.classList.toggle("hidden", loading);
  if (spinner) spinner.classList.toggle("hidden", !loading);
}
