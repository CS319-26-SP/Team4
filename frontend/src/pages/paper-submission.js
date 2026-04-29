// ---------------------------------------------------------------------------
// paper-submission.js — "Submit Paper" dashboard section controller
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { createPaper, updatePaperStatus } from "./papers.js";
import { getCurrentUser } from "../services/lab-api.js";

let inited = false;
let venuesLoaded = false;

// Lab members available as co-authors, and the currently selected ones
let availableMembers = [];          // [{user_id, full_name, email}] — excludes current user
let selectedCoAuthors = [];         // [{user_id, name, email}]

/** Called by dashboard.js whenever the Submit Paper section is shown. */
export function showPaperSubmission() {
  if (!inited) {
    wireForm();
    inited = true;
  }
  if (!venuesLoaded) loadVenues();
  // Always refresh members so lab switches are reflected
  loadMembers();
  clearMessages();
}

// ── Venues ─────────────────────────────────────────────────────────────────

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
    // Non-fatal
  }
}

// ── Lab members ─────────────────────────────────────────────────────────────

async function loadMembers() {
  try {
    const [res, me] = await Promise.all([
      apiRequest("/labs/current/directory"),
      getCurrentUser().catch(() => null),
    ]);
    const currentUserId = me?.user_id ? String(me.user_id) : "";

    // Auto-add the lab director as a locked (non-removable) co-author
    const director = (res.members || []).find((m) => m.is_director);
    selectedCoAuthors = selectedCoAuthors.filter((c) => !c.locked);
    if (director && String(director.user_id) !== currentUserId) {
      selectedCoAuthors.unshift({
        user_id: director.user_id,
        name: director.full_name || director.email,
        email: director.email,
        locked: true,
      });
    }

    availableMembers = (res.members || []).filter(
      (m) => String(m.user_id) !== currentUserId && !m.is_director
    );
    renderCoAuthorTags();
    renderMemberPicker();
  } catch {
    availableMembers = [];
    renderMemberPicker();
  }
}

function renderMemberPicker() {
  const pickerWrap = document.getElementById("sp-member-picker-wrap");
  if (!pickerWrap) return;

  // Build the set of already-selected user_ids for the dropdown
  const selectedIds = new Set(selectedCoAuthors.map((c) => c.user_id));
  const unselected = availableMembers.filter((m) => !selectedIds.has(m.user_id));

  pickerWrap.innerHTML = unselected.length
    ? `<select id="sp-member-select" class="ld-input" style="flex:1;font-size:.82rem;">
        <option value="">— Select a lab member —</option>
        ${unselected.map((m) => `<option value="${escAttr(m.user_id)}">${escHtml(m.full_name || m.email)} &lt;${escHtml(m.email)}&gt;</option>`).join("")}
       </select>
       <button type="button" id="sp-coauthor-add" class="btn btn-ghost btn-sm" style="padding:2px 10px;white-space:nowrap;">+ Add</button>`
    : `<span style="font-size:.82rem;color:var(--text-secondary);">All lab members added.</span>`;

  document.getElementById("sp-coauthor-add")?.addEventListener("click", () => {
    const sel = document.getElementById("sp-member-select");
    if (!sel || !sel.value) return;
    const member = availableMembers.find((m) => m.user_id === sel.value);
    if (!member) return;
    selectedCoAuthors.push({ user_id: member.user_id, name: member.full_name || member.email, email: member.email });
    renderCoAuthorTags();
    renderMemberPicker();
  });
}

function renderCoAuthorTags() {
  const list = document.getElementById("sp-coauthors");
  if (!list) return;
  if (!selectedCoAuthors.length) {
    list.innerHTML = '<span style="font-size:.8rem;color:var(--text-secondary);">No co-authors added.</span>';
    return;
  }
  list.innerHTML = selectedCoAuthors.map((ca, idx) => `
    <div class="coauthor-row" style="display:flex;align-items:center;gap:8px;padding:4px 0;">
      <span style="font-size:.83rem;flex:1;">${escHtml(ca.name)} <span style="color:var(--text-secondary);">&lt;${escHtml(ca.email)}&gt;</span></span>
      ${ca.locked
        ? `<span style="font-size:.75rem;color:var(--text-secondary);white-space:nowrap;">Lab Director</span>`
        : `<button type="button" class="btn btn-ghost btn-sm ca-remove" data-idx="${idx}" style="padding:1px 6px;color:#ef4444;">×</button>`}
    </div>`).join("");

  list.querySelectorAll(".ca-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = parseInt(btn.dataset.idx, 10);
      selectedCoAuthors.splice(idx, 1);
      renderCoAuthorTags();
      renderMemberPicker();
    });
  });
}

function collectCoAuthors() {
  return selectedCoAuthors.map((ca) => ({ user_id: ca.user_id ?? null, name: ca.name, email: ca.email }));
}

// ── Form wiring ─────────────────────────────────────────────────────────────

function wireForm() {
  // Inject the member picker wrapper right before the co-author tag list
  const coauthorsEl = document.getElementById("sp-coauthors");
  if (coauthorsEl && !document.getElementById("sp-member-picker-wrap")) {
    const wrap = document.createElement("div");
    wrap.id = "sp-member-picker-wrap";
    wrap.style.cssText = "display:flex;gap:6px;align-items:center;margin-bottom:6px;";
    coauthorsEl.parentElement.insertBefore(wrap, coauthorsEl);
  }

  // Hide the original static "Add co-author" button — we replaced it
  const staticAddBtn = document.getElementById("sp-coauthor-add");
  if (staticAddBtn && !staticAddBtn.closest("#sp-member-picker-wrap")) {
    staticAddBtn.style.display = "none";
  }

  const form = document.getElementById("submit-paper-form");
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleSave({ submit: true });
  });

  document.getElementById("sp-save-draft")?.addEventListener("click", () => {
    handleSave({ submit: false });
  });

  renderCoAuthorTags();
}

function readFormPayload() {
  const title = document.getElementById("sp-title").value.trim();
  if (!title) throw new Error("Title is required");

  const overleaf_link = document.getElementById("sp-overleaf").value.trim();
  if (!overleaf_link) throw new Error("Overleaf link is required");
  if (!/^https?:\/\/([a-z0-9-]+\.)*overleaf\.com\//i.test(overleaf_link)) {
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
    use_ai:            false,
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
  selectedCoAuthors = [];
  renderCoAuthorTags();
  renderMemberPicker();
}

// ── UI helpers ──────────────────────────────────────────────────────────────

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

function escHtml(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

function escAttr(s) {
  return String(s ?? "").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}
