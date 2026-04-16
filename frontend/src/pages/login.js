// ---------------------------------------------------------------------------
// login.js — Login form handler
// ---------------------------------------------------------------------------
import { login as apiLogin } from "../services/auth.js";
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

    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    const remember = document.getElementById("login-remember")?.checked || false;
    const mode = document.getElementById("auth-page")?.dataset.authMode || "reviewer";

    if (!email || !password) {
      showError("Please fill in all fields");
      return;
    }

    const btn = document.getElementById("login-btn");
    setLoading(btn, true);

    try {
      const user = await apiLogin({ email, password });
      // The welcome page CTA splits sign-in into two visual modes, but the
      // server decides the real role. Coordinator status is derived from
      // lab membership: a user is a coordinator if they direct at least one lab.
      const isDirector = (user.labs ?? []).some((l) => l.is_director);
      if (mode === "coordinator" && !isDirector) {
        showError("This account is not a lab coordinator.");
        return;
      }
      if (mode !== "coordinator" && isDirector) {
        showError("Lab coordinators must use the coordinator sign-in.");
        return;
      }
      localStorage.setItem("remember_me", remember ? "1" : "0");
      showSuccess("Login successful! Redirecting…");
      setTimeout(() => onLoginSuccess(user), 400);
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
  const text = btn.querySelector(".btn-text");
  const arrow = btn.querySelector(".btn-arrow") || btn.querySelector(".btn-icon");
  const spinner = btn.querySelector(".btn-spinner");
  if (text) text.style.opacity = loading ? "0" : "1";
  if (arrow) arrow.classList.toggle("hidden", loading);
  if (spinner) spinner.classList.toggle("hidden", !loading);
}
