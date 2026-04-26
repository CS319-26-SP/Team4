// ---------------------------------------------------------------------------
// paper-submission.js — "Submit Paper" dashboard section controller
//
// Wires the submit-paper form to the real backend:
//   POST /auth/papers           — create draft (requires overleaf_link)
//   PATCH /auth/papers/{id}/status — flip draft → submitted
//   GET  /venues                — populate venue dropdown
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import {
  createPaper,
  updatePaperStatus,
} from "./papers.js";

let inited = false;
let venuesLoaded = false;

/** Called by dashboard.js whenever the Submit Paper section is shown. */
export function showPaperSubmission() {
  if (!inited) {
    wireForm();
    addCoAuthorRow();
    inited = true;
  }
  if (!venuesLoaded) {
    loadVenues();
  }
  clearMessages();
}

// ── Venues ────────────────────────────────────────────────────────────────

async function loadVenues() {
  const select = document.getElementById("sp-venue");
  if (!select) return;
  try {
    const venues = await apiRequest("/venues");
    for (const v of venues) {
      const opt = document.createElement("option");
      opt.value = v.venue_id;
      opt.textContent = v.name + (v.deadline ? ` (due ${v.deadline})` : "");
      select.appendChild(opt);
    }
    venuesLoaded = true;
  } catch {
    // Non-fatal — user can still submit without a venue.
  }
}

// ── Co-author rows ────────────────────────────────────────────────────────

function addCoAuthorRow(prefill = { name: "", email: "" }) {
  const list = document.getElementById("sp-coauthors");
  if (!list) return;
  const row = document.createElement("div");
  row.className = "coauthor-row";
  row.innerHTML = `
    <input type="text"  class="ca-name"  placeholder="Full name" value="${escapeAttr(prefill.name)}" />
    <input type="email" class="ca-email" placeholder="Email"    value="${escapeAttr(prefill.email)}" />
    <button type="button" class="btn btn-ghost btn-sm ca-remove">×</button>
  `;
  row.querySelector(".ca-remove").addEventListener("click", () => row.remove());
  list.appendChild(row);
}

function collectCoAuthors() {
  return Array.from(document.querySelectorAll("#sp-coauthors .coauthor-row"))
    .map((row) => ({
      name:  row.querySelector(".ca-name").value.trim(),
      email: row.querySelector(".ca-email").value.trim(),
    }))
    .filter((ca) => ca.name && ca.email);
}

// ── Form wiring ───────────────────────────────────────────────────────────

function wireForm() {
  document.getElementById("sp-coauthor-add")?.addEventListener("click", () => addCoAuthorRow());

  const form = document.getElementById("submit-paper-form");
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleSave({ submit: true });
  });

  document.getElementById("sp-save-draft")?.addEventListener("click", () => {
    handleSave({ submit: false });
  });
}

function readFormPayload() {
  const title = document.getElementById("sp-title").value.trim();
  if (!title) throw new Error("Title is required");

  const overleaf_link = document.getElementById("sp-overleaf").value.trim();
  if (!overleaf_link) throw new Error("Overleaf link is required");
  if (!overleaf_link.startsWith("https://www.overleaf.com/")) {
    throw new Error("Please enter a valid Overleaf URL (https://www.overleaf.com/...)");
  }

  const keywordsRaw = document.getElementById("sp-keywords").value.trim();
  const venueId = document.getElementById("sp-venue").value || null;

  return {
    title,
    overleaf_link,
    short_description: document.getElementById("sp-desc").value.trim() || null,
    subject_area:      document.getElementById("sp-subject").value.trim() || null,
    keywords:          keywordsRaw ? keywordsRaw.split(",").map((k) => k.trim()).filter(Boolean) : null,
    venue_id:          venueId,
    use_ai:            document.getElementById("sp-use-ai").checked,
    co_authors:        collectCoAuthors(),
  };
}

async function handleSave({ submit }) {
  clearMessages();
  const btn = submit
    ? document.getElementById("sp-submit")
    : document.getElementById("sp-save-draft");

  let payload;
  try {
    payload = readFormPayload();
  } catch (err) {
    showError(err.message);
    return;
  }

  setLoading(btn, true);
  try {
    const paper = await createPaper(payload);

    if (submit) {
      await updatePaperStatus(paper.paper_id, "pending_coordinator_approval");
      showSuccess("Paper submitted for coordinator approval.");
    } else {
      showSuccess("Draft saved.");
    }

    window.dispatchEvent(new CustomEvent("papers-updated"));
    resetForm();
  } catch (err) {
    showError(err.message || "Could not save the paper.");
  } finally {
    setLoading(btn, false);
  }
}

function resetForm() {
  document.getElementById("submit-paper-form")?.reset();
  const list = document.getElementById("sp-coauthors");
  if (list) list.innerHTML = "";
  addCoAuthorRow();
}

// ── UI helpers ────────────────────────────────────────────────────────────

function showError(msg) {
  const el = document.getElementById("submit-paper-error");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}

function showSuccess(msg) {
  const el = document.getElementById("submit-paper-success");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}

function clearMessages() {
  document.getElementById("submit-paper-error")?.classList.add("hidden");
  document.getElementById("submit-paper-success")?.classList.add("hidden");
}

function setLoading(btn, loading) {
  if (!btn) return;
  btn.disabled = loading;
}

function escapeAttr(s) {
  return String(s ?? "").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}
