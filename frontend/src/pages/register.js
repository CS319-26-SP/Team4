// ---------------------------------------------------------------------------
// register.js — Register form handler
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { saveToken } from "../services/auth.js";
import { showError, showSuccess, hideMessages } from "../components/banner.js";

/**
 * @param {Function} onRegisterSuccess  callback after successful registration
 */
export function initRegisterForm(onRegisterSuccess) {
  const form = document.getElementById("register-form");
  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMessages();

    const full_name  = document.getElementById("reg-name").value.trim();
    const email      = document.getElementById("reg-email").value.trim();
    const password   = document.getElementById("reg-password").value;
    const confirm    = document.getElementById("reg-confirm-password").value;
    const department = document.getElementById("reg-department").value;
    const lab        = document.getElementById("reg-lab").value;
    const bilkent_id = document.getElementById("reg-bilkent-id").value.trim() || null;

    // Client-side validation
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
    if (!department) {
      showError("Please select a department");
      return;
    }
    if (!lab) {
      showError("Please select a laboratory");
      return;
    }

    const btn = document.getElementById("register-btn");
    setLoading(btn, true);

    try {
      const data = await apiRequest("/auth/register", {
        method: "POST",
        body: JSON.stringify({ email, password, full_name, bilkent_id }),
      });

      saveToken(data.access_token);
      localStorage.setItem("selected_lab", lab);
      showSuccess("Account created! Redirecting…");

      setTimeout(() => onRegisterSuccess(), 600);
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
