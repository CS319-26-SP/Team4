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

const _AGENT_BASE = import.meta.env.VITE_AGENT_BASE ?? "http://localhost:8001";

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
  document.getElementById("sp-overleaf")?.addEventListener("blur", fetchFromOverleaf);

  const form = document.getElementById("submit-paper-form");
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleSave({ submit: true });
  });

  document.getElementById("sp-save-draft")?.addEventListener("click", () => {
    handleSave({ submit: false });
  });
}

async function fetchFromOverleaf() {
  const urlInput = document.getElementById("sp-overleaf");
  const url = urlInput?.value.trim();
  if (!url) return;
  if (!url.startsWith("https://www.overleaf.com/")) {
    setFetchStatus("Must be a valid Overleaf URL (https://www.overleaf.com/...).", "var(--color-error, #e53)");
    return;
  }

  if (urlInput) urlInput.disabled = true;
  setFetchStatus("Fetching metadata from Overleaf…", "var(--color-info, #2563eb)");

  try {
    const resp = await fetch(`${_AGENT_BASE}/api/v1/quick-metadata`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ overleaf_url: url }),
    });
    if (!resp.ok) throw new Error(`Agent error ${resp.status}`);
    const meta = await resp.json();

    let filled = 0;

    const titleEl = document.getElementById("sp-title");
    if (titleEl && !titleEl.value.trim() && meta.title) { titleEl.value = meta.title; filled++; }

    const descEl = document.getElementById("sp-desc");
    if (descEl && !descEl.value.trim() && meta.abstract) { descEl.value = meta.abstract; filled++; }

    const subjectEl = document.getElementById("sp-subject");
    if (subjectEl && !subjectEl.value.trim() && meta.subject_area) { subjectEl.value = meta.subject_area; filled++; }

    if (meta.authors?.length) {
      const list = document.getElementById("sp-coauthors");
      if (list) list.innerHTML = "";
      for (const author of meta.authors) {
        const name = typeof author === "object" ? (author.name || "") : String(author);
        const email = typeof author === "object" ? (author.email || "") : "";
        if (name.trim()) addCoAuthorRow({ name: name.trim(), email: email.trim() });
      }
      filled++;
    }

    setFetchStatus(
      filled ? `Filled ${filled} field${filled !== 1 ? "s" : ""} from Overleaf. Review and edit as needed.`
             : "No metadata found — fill the fields manually.",
      filled ? "var(--color-success, #16a34a)" : "var(--text-secondary)"
    );
  } catch {
    setFetchStatus("Could not fetch metadata. Check the URL or try again later.", "var(--color-error, #e53)");
  } finally {
    if (urlInput) urlInput.disabled = false;
  }
}

function setFetchStatus(msg, color) {
  const el = document.getElementById("sp-fetch-status");
  if (!el) return;
  el.textContent = msg;
  el.style.color = color || "var(--text-secondary)";
}

function readFormPayload() {
  const title = document.getElementById("sp-title")?.value.trim() || null;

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
  setFetchStatus("", "");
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
