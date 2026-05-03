// ---------------------------------------------------------------------------
// join-lab.js — Author "Join a lab" banner + modal
//
// Shown on the researcher dashboard when the user has zero lab memberships.
// Authors join by entering an invitation code from their coordinator.
//
// On success, stores the new lab as the active lab and reloads the page so
// the dashboard re-mounts with the freshly-joined lab in context.
// ---------------------------------------------------------------------------
import { joinLabByCode } from "../services/lab-api.js";

let inited = false;

/**
 * Initializes the "Join a lab" banner on the researcher dashboard.
 *
 * Shows the banner when the user has zero lab memberships, otherwise hides
 * it. Wires up the open/close/submit click handlers exactly once across
 * dashboard re-mounts via the module-scope `inited` flag. Called from
 * dashboard.js after the current user payload is loaded.
 *
 * @param {Object} user - The current user object as returned by /auth/me.
 * @param {Array} [user.labs] - The list of the user's lab memberships.
 * @returns {void}
 */
export function initJoinLab(user) {
  const banner = document.getElementById("join-lab-banner");
  if (!banner) return;

  const hasLab = Array.isArray(user?.labs) && user.labs.length > 0;
  banner.classList.toggle("hidden", hasLab);

  if (!inited) {
    wireStatic();
    inited = true;
  }
}

/**
 * Attaches click listeners to the static elements of the join-lab banner and
 * modal: the "Join a lab" open button (#join-lab-open-btn), every element
 * with [data-join-close] for closing the modal, and the submit button
 * (#join-by-code-btn). Idempotent — guarded by the module-scope `inited` flag.
 *
 * @returns {void}
 */
function wireStatic() {
  document.getElementById("join-lab-open-btn")?.addEventListener("click", () => {
    openModal();
  });

  document.querySelectorAll("[data-join-close]").forEach((el) => {
    el.addEventListener("click", () => closeModal());
  });

  document.getElementById("join-by-code-btn")?.addEventListener("click", handleJoinByCode);
}

/**
 * Reveals the join-lab modal (#join-lab-modal) and clears any previous error
 * messages so the user starts with a clean form.
 *
 * @returns {void}
 */
function openModal() {
  document.getElementById("join-lab-modal")?.classList.remove("hidden");
  clearErrors();
}

/**
 * Hides the join-lab modal and resets the invitation-code input field.
 *
 * @returns {void}
 */
function closeModal() {
  document.getElementById("join-lab-modal")?.classList.add("hidden");
  const codeInput = document.getElementById("join-code-input");
  if (codeInput) codeInput.value = "";
}

/**
 * Hides the inline error banner inside the join-lab modal.
 *
 * @returns {void}
 */
function clearErrors() {
  document.getElementById("join-error")?.classList.add("hidden");
}

/**
 * Sets the text content of an error element by id and reveals it.
 *
 * @param {string} id - DOM id of the error element to populate.
 * @param {string} message - Error message text to display.
 * @returns {void}
 */
function showError(id, message) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = message;
  el.classList.remove("hidden");
}

// ── Actions ───────────────────────────────────────────────────────────────

/**
 * Handles the join-by-code submit button click. Reads the invitation code,
 * validates it is non-empty, and calls the lab-api joinLabByCode helper.
 *
 * On success delegates to {@link succeed} to persist the new active lab and
 * reload the page. On failure surfaces the backend error in the inline error
 * banner and re-enables the submit button.
 *
 * @async
 * @returns {Promise<void>}
 */
async function handleJoinByCode() {
  const input = document.getElementById("join-code-input");
  const btn = document.getElementById("join-by-code-btn");
  const code = (input?.value || "").trim();
  if (!code) {
    showError("join-error", "Please enter an invitation code.");
    return;
  }
  clearErrors();
  btn.disabled = true;
  try {
    const result = await joinLabByCode(code);
    succeed(result);
  } catch (err) {
    showError("join-error", err.message);
    btn.disabled = false;
  }
}

/**
 * Persists the newly joined lab as the active lab in localStorage and reloads
 * the page so the dashboard re-mounts with the new lab in context and the
 * banner disappears.
 *
 * @param {Object} result - The join response from the backend.
 * @param {string} result.lab_id - UUID of the joined lab.
 * @param {string} result.lab_name - Display name of the joined lab.
 * @returns {void}
 */
function succeed(result) {
  localStorage.setItem("active_lab_id", result.lab_id);
  localStorage.setItem("active_lab_name", result.lab_name);
  localStorage.setItem("active_lab_is_director", "0");
  // Simplest reliable path: reload so the dashboard re-mounts with the new
  // lab in context and the banner disappears.
  window.location.reload();
}
