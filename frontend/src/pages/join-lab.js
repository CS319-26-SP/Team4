// ---------------------------------------------------------------------------
// join-lab.js — Author "Join a lab" banner + modal
//
// Shown on the researcher dashboard when the user has zero lab memberships.
// Offers two ways to join:
//   1. Enter an invitation code.
//   2. Paste an invitation link (full URL or just the token).
//
// On success, stores the new lab as the active lab and reloads the page so
// the dashboard re-mounts with the freshly-joined lab in context.
// ---------------------------------------------------------------------------
import { joinLabByCode, joinLabByToken, previewInvitation } from "../services/lab-api.js";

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

  document.querySelectorAll("[data-join-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.joinTab));
  });

  document.getElementById("join-by-code-btn")?.addEventListener("click", handleJoinByCode);
  document.getElementById("join-by-token-btn")?.addEventListener("click", handleJoinByToken);

  const linkInput = document.getElementById("join-link-input");
  linkInput?.addEventListener("input", debounce(handleLinkPreview, 300));
}

function openModal() {
  document.getElementById("join-lab-modal")?.classList.remove("hidden");
  switchTab("code");
  clearErrors();
}

function closeModal() {
  document.getElementById("join-lab-modal")?.classList.add("hidden");
  document.getElementById("join-code-input").value = "";
  document.getElementById("join-link-input").value = "";
  document.getElementById("join-preview")?.classList.add("hidden");
}

function switchTab(name) {
  document.querySelectorAll(".join-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.joinTab === name);
  });
  document.getElementById("join-tab-code")?.classList.toggle("hidden", name !== "code");
  document.getElementById("join-tab-link")?.classList.toggle("hidden", name !== "link");
  clearErrors();
}

function clearErrors() {
  document.getElementById("join-error")?.classList.add("hidden");
  document.getElementById("join-error-link")?.classList.add("hidden");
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

async function handleJoinByToken() {
  const input = document.getElementById("join-link-input");
  const btn = document.getElementById("join-by-token-btn");
  const token = extractToken(input?.value || "");
  if (!token) {
    showError("join-error-link", "Please paste an invitation link.");
    return;
  }
  clearErrors();
  btn.disabled = true;
  try {
    const result = await joinLabByToken(token);
    succeed(result);
  } catch (err) {
    showError("join-error-link", err.message);
    btn.disabled = false;
  }
}

async function handleLinkPreview() {
  const input = document.getElementById("join-link-input");
  const preview = document.getElementById("join-preview");
  if (!input || !preview) return;
  const token = extractToken(input.value || "");
  if (!token) {
    preview.classList.add("hidden");
    return;
  }
  try {
    const info = await previewInvitation(token);
    const typeLabel = info.member_type === "guest" ? "Guest invitation" : "Member invitation";
    const typeBadge = `<span class="lm-invite-type ${info.member_type === "guest" ? "guest" : "member"}">${typeLabel}</span>`;
    preview.innerHTML = `
      <div class="join-preview-top">
        <strong>${escapeHtml(info.lab_name)}</strong>
        ${info.is_usable ? '<span class="lm-invite-state active">Valid</span>' : '<span class="lm-invite-state inactive">Unavailable</span>'}
        ${typeBadge}
      </div>
      <div class="join-preview-meta">Director: ${escapeHtml(info.director_name)}</div>
    `;
    preview.classList.remove("hidden");
  } catch {
    preview.classList.add("hidden");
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

// ── Helpers ───────────────────────────────────────────────────────────────

function extractToken(raw) {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  try {
    const url = new URL(trimmed);
    const fromQuery = url.searchParams.get("join");
    if (fromQuery) return fromQuery;
  } catch (_) {
    // Not a URL — treat as raw token.
  }
  return trimmed;
}

function debounce(fn, ms) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}

function escapeHtml(s) {
  const div = document.createElement("div");
  div.textContent = s == null ? "" : String(s);
  return div.innerHTML;
}
