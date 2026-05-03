// ---------------------------------------------------------------------------
// register.js — Register form handler
// ---------------------------------------------------------------------------
import { registerAuthor, registerCoordinator } from "../services/auth.js";
import { showError, showSuccess, hideMessages } from "../components/banner.js";
import { validateUni, validateDept, initUniCombo, initDeptCombo } from "../components/uni-combo.js";

/**
 * @param {Function} onRegisterSuccess  callback after successful registration
 */
export function initRegisterForm(onRegisterSuccess) {
  const form = document.getElementById("register-form");
  if (!form) return;

  initUniCombo("reg-uni", "uni-dropdown", "uni-combo-wrap");
  initDeptCombo("reg-coord-department", "reg-dept-dropdown", "reg-dept-combo-wrap");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMessages();

    const authMode = document.getElementById("auth-page")?.dataset.authMode || "reviewer";
    const btn = document.getElementById("register-btn");

    const full_name = document.getElementById("reg-name").value.trim();
    const email = document.getElementById("reg-email").value.trim();
    const password = document.getElementById("reg-password").value;
    const confirm = document.getElementById("reg-confirm-password").value;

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
      const title = document.getElementById("reg-title")?.value;
      const uni = document.getElementById("reg-uni")?.value.trim();
      const department = document.getElementById("reg-coord-department")?.value.trim();
      const labName = document.getElementById("reg-lab-name")?.value.trim();
      const area = document.getElementById("reg-area")?.value.trim();

      if (!title || !uni || !department || !labName || !area) {
        showError("Please fill in all lab details");
        return;
      }

      const uniError = validateUni(uni);
      if (uniError) { showError(uniError); document.getElementById("reg-uni")?.focus(); return; }
      const deptError = validateDept(department);
      if (deptError) { showError(deptError); document.getElementById("reg-coord-department")?.focus(); return; }

      setLoading(btn, true);
      try {
        const website = document.getElementById("reg-website")?.value.trim() || null;
        const notes = document.getElementById("reg-notes")?.value.trim() || null;
        const result = await registerCoordinator({
          full_name,
          email,
          password,
          title,
          university: uni,
          department,
          lab_name: labName,
          research_area: area,
          website,
          notes,
        });
        onRegisterSuccess({ mode: "coordinator", email, detail: result?.detail });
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
      onRegisterSuccess({ mode: "author", email });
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
  const icon = btn.querySelector(".btn-arrow") || btn.querySelector(".btn-icon");
  const spinner = btn.querySelector(".btn-spinner");
  if (text) text.style.opacity = loading ? "0" : "1";
  if (icon) icon.classList.toggle("hidden", loading);
  if (spinner) spinner.classList.toggle("hidden", !loading);
}
