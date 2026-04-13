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
    const lab      = document.getElementById("login-lab").value;
    // Coordinator mode locks the role; reviewer mode reads the dropdown.
    const authMode = document.getElementById("auth-page")?.dataset.authMode || "reviewer";
    const uiRole   = authMode === "coordinator"
      ? "lab_coordinator"
      : (document.getElementById("login-role")?.value || "researcher");

    if (!email || !password) {
      showError("Please fill in all fields");
      return;
    }
    if (!lab) {
      showError("Please select a laboratory");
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
      localStorage.setItem("selected_lab", lab);
      localStorage.setItem("ui_role", uiRole);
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
