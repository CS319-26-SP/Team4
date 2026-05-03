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

/** Called from dashboard.js after user data is loaded. */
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

function wireStatic() {
  document.getElementById("join-lab-open-btn")?.addEventListener("click", () => {
    openModal();
  });

  document.querySelectorAll("[data-join-close]").forEach((el) => {
    el.addEventListener("click", () => closeModal());
  });

  document.getElementById("join-by-code-btn")?.addEventListener("click", handleJoinByCode);
}

function openModal() {
  document.getElementById("join-lab-modal")?.classList.remove("hidden");
  clearErrors();
}

function closeModal() {
  document.getElementById("join-lab-modal")?.classList.add("hidden");
  const codeInput = document.getElementById("join-code-input");
  if (codeInput) codeInput.value = "";
}

function clearErrors() {
  document.getElementById("join-error")?.classList.add("hidden");
}

function showError(id, message) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = message;
  el.classList.remove("hidden");
}

// ── Actions ───────────────────────────────────────────────────────────────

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

function succeed(result) {
  localStorage.setItem("active_lab_id", result.lab_id);
  localStorage.setItem("active_lab_name", result.lab_name);
  localStorage.setItem("active_lab_is_director", "0");
  // Simplest reliable path: reload so the dashboard re-mounts with the new
  // lab in context and the banner disappears.
  window.location.reload();
}
