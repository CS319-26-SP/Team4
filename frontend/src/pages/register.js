// ---------------------------------------------------------------------------
// register.js — Register form handler
// ---------------------------------------------------------------------------
import { registerAuthor, registerCoordinator } from "../services/auth.js";
import { showError, showSuccess, hideMessages } from "../components/banner.js";
import { validateUni, validateDept, initUniCombo, initDeptCombo } from "../components/uni-combo.js";

/**
 * Attaches the submit handler to the registration form and initialises the
 * university and department combo-box components.
 *
 * Reads the hidden `data-auth-mode` attribute on `#auth-page` to branch
 * between coordinator registration (creates a new lab) and
 * reviewer/author registration. Validates required fields, password
 * strength, and password confirmation before calling the appropriate auth
 * service function. On success, invokes the provided callback with a result
 * object describing the registration mode and the registered email address.
 *
 * @param {Function} onRegisterSuccess - Callback invoked after a successful
 *   registration API call. Receives `{ mode: "coordinator"|"author",
 *   email: string, detail?: string }`.
 * @returns {void}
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

/**
 * Toggles the registration submit button into a loading state while the
 * API request is in flight, preventing duplicate submissions.
 *
 * Hides the `.btn-text` label (via `opacity`) and any `.btn-arrow` /
 * `.btn-icon` element, and reveals the `.btn-spinner` element while loading.
 * All changes are reversed when `loading` is `false`.
 *
 * @param {HTMLButtonElement|null} btn - The submit button element to update.
 *   A `null` value is silently ignored.
 * @param {boolean} loading - `true` to enter the loading state; `false` to
 *   restore the button to its interactive state.
 * @returns {void}
 */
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
