// ---------------------------------------------------------------------------
// paper-submission.js — "Submit Paper" dashboard section controller
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { createPaper, updatePaperStatus } from "./papers.js";
import { getCurrentUser, resubmitPaper, uploadFeedbackFile } from "../services/lab-api.js";

const _AGENT_BASE = import.meta.env.VITE_AGENT_BASE ?? "http://localhost:8001";
const OVERLEAF_PROJECT_URL_RE =
  /^https?:\/\/([a-z0-9-]+\.)*overleaf\.com\/(?:(?:project|read|docs|articles)\/[A-Za-z0-9]+|[A-Za-z0-9]+)(?:[/?#].*)?$/i;

let inited = false;
let venuesCache = null;

// Lab members available as co-authors, and the currently selected ones
let availableMembers = []; // [{user_id, full_name, email}] — excludes current user
let selectedCoAuthors = []; // [{user_id, name, email}]

// Resubmit-mode state
let resubmitMode = false;
let resubmitPaperId = null;
let resubmitExcludeVenueId = null; // venue that rejected the paper
let resubmitNextVersion = ""; // e.g. "v2.0"
let pendingFeedbackFile = null;

/**
 * Initialises the Submit Paper section and resets it to fresh-submit mode.
 * Called by dashboard.js whenever the Submit Paper section is shown. If the
 * section has not been wired before, the form event listeners are attached on
 * the first call. After wiring, venues and lab members are loaded and any
 * previous resubmit state is cleared.
 *
 * @returns {void}
 */
export function showPaperSubmission() {
  if (!inited) {
    wireForm();
    inited = true;
  }
  // Reset to fresh-submit mode by default. prefillForResubmit (called right
  // after navigation when the user clicked Resubmit) will toggle the mode
  // back on and refill the form.
  exitResubmitMode();
  loadVenues();
  loadMembers();
  clearMessages();
  updateResubmitChrome();
}

/**
 * Switches the form into resubmit mode and pre-fills it from the rejected paper.
 * Computes the next semantic version label (e.g. "v2.0"), filters the rejected
 * venue from the venue dropdown, and reloads lab members. Called from
 * dashboard.js when the user clicks "Resubmit" on a rejected paper.
 *
 * @async
 * @param {Object} paper - The rejected paper object from the API.
 * @param {string} paper.paper_id - UUID of the paper to resubmit.
 * @param {string} [paper.venue_id] - ID of the venue that rejected the paper.
 * @param {string} [paper.version] - Current version string (e.g. "v1.0").
 * @param {string} [paper.title] - Paper title to pre-fill.
 * @param {string} [paper.overleaf_link] - Overleaf URL to pre-fill.
 * @param {string} [paper.short_description] - Abstract to pre-fill.
 * @param {string} [paper.subject_area] - Subject area to pre-fill.
 * @param {string|string[]} [paper.keywords] - Keywords to pre-fill.
 * @returns {Promise<void>}
 */
export async function prefillForResubmit(paper) {
  if (!inited) {
    wireForm();
    inited = true;
  }
  resubmitMode = true;
  resubmitPaperId = paper.paper_id;
  resubmitExcludeVenueId = paper.venue_id || null;
  // Compute next version label for the banner
  try {
    const major =
      parseInt(
        String(paper.version || "v1.0")
          .replace(/^v/i, "")
          .split(".")[0],
        10
      ) || 1;
    resubmitNextVersion = `v${major + 1}.0`;
  } catch {
    resubmitNextVersion = "v2.0";
  }
  pendingFeedbackFile = null;

  // Prefill text fields
  setVal("sp-title", paper.title || "");
  setVal("sp-overleaf", paper.overleaf_link || "");
  setVal("sp-desc", paper.short_description || "");
  setVal("sp-subject", paper.subject_area || "");
  setVal(
    "sp-keywords",
    Array.isArray(paper.keywords) ? paper.keywords.join(", ") : paper.keywords || ""
  );

  // Reload venues with the rejected venue filtered out, then select something else
  await loadVenues({ excludeVenueId: resubmitExcludeVenueId });
  await loadMembers();
  clearMessages();
  updateResubmitChrome();
}

/**
 * Cancels resubmission mode and restores the form to fresh-submit state.
 * Clears all resubmit-specific state variables so the next form submission
 * creates a brand-new paper rather than updating an existing one.
 *
 * @returns {void}
 */
function exitResubmitMode() {
  resubmitMode = false;
  resubmitPaperId = null;
  resubmitExcludeVenueId = null;
  resubmitNextVersion = "";
  pendingFeedbackFile = null;
}

// ── Venues ─────────────────────────────────────────────────────────────────

/**
 * Fetches the current lab's venue list from the API and populates the venue
 * dropdown. Always re-fetches (no cross-visit cache) so newly approved venues
 * appear immediately. If {@link excludeVenueId} is provided the matching
 * option is omitted — used during resubmission to prevent selecting the venue
 * that already rejected the paper.
 *
 * @async
 * @param {Object} [options={}] - Optional configuration.
 * @param {string|null} [options.excludeVenueId=null] - Venue ID to exclude from the dropdown.
 * @returns {Promise<void>}
 */
async function loadVenues({ excludeVenueId = null } = {}) {
  const select = document.getElementById("sp-venue");
  if (!select) return;
  try {
    // Always refetch — a newly-approved venue request must show up
    // immediately the next time this page renders, so caching across
    // page visits is wrong here.
    venuesCache = await apiRequest("/venues");
    // Reset
    select.innerHTML = '<option value="">— None —</option>';
    for (const v of venuesCache) {
      if (excludeVenueId && String(v.venue_id) === String(excludeVenueId)) continue;
      const opt = document.createElement("option");
      opt.value = v.venue_id;
      opt.textContent = v.name;
      select.appendChild(opt);
    }
  } catch {
    // No active lab / unauthorized — drop any stale options from a
    // previous session so a different user's venues don't appear here.
    venuesCache = [];
    select.innerHTML = '<option value="">— None —</option>';
  }
}

// ── Lab members ─────────────────────────────────────────────────────────────

/**
 * Fetches lab members from the directory endpoint and rebuilds the co-author
 * picker. The current user is excluded from the selectable list. The lab
 * director is automatically added as a locked co-author (cannot be removed).
 * After loading, both the tag list and the member picker dropdown are
 * re-rendered to reflect the updated state.
 *
 * @async
 * @returns {Promise<void>}
 */
async function loadMembers() {
  try {
    const [res, me] = await Promise.all([
      apiRequest("/labs/current/directory"),
      getCurrentUser().catch(() => null),
    ]);
    const currentUserId = me?.user_id ? String(me.user_id) : "";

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

/**
 * Renders the member picker dropdown that lets the author add lab members as
 * co-authors. Only members who have not yet been selected are shown. Wires the
 * "+ Add" button to push the selected member into {@link selectedCoAuthors} and
 * refresh both the tag list and the picker.
 *
 * @returns {void}
 */
function renderMemberPicker() {
  const pickerWrap = document.getElementById("sp-member-picker-wrap");
  if (!pickerWrap) return;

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
    selectedCoAuthors.push({
      user_id: member.user_id,
      name: member.full_name || member.email,
      email: member.email,
    });
    renderCoAuthorTags();
    renderMemberPicker();
  });
}

/**
 * Renders the list of currently selected co-authors as inline tag rows.
 * Each non-locked co-author gets a remove button (×) that splices them from
 * {@link selectedCoAuthors} and re-renders both the tags and the picker.
 * The lab director entry is displayed with a "Lab Director" label and cannot
 * be removed.
 *
 * @returns {void}
 */
function renderCoAuthorTags() {
  const list = document.getElementById("sp-coauthors");
  if (!list) return;
  if (!selectedCoAuthors.length) {
    list.innerHTML =
      '<span style="font-size:.8rem;color:var(--text-secondary);">No co-authors added.</span>';
    return;
  }
  list.innerHTML = selectedCoAuthors
    .map(
      (ca, idx) => `
    <div class="coauthor-row" style="display:flex;align-items:center;gap:8px;padding:4px 0;">
      <span style="font-size:.83rem;flex:1;">${escHtml(ca.name)} <span style="color:var(--text-secondary);">&lt;${escHtml(ca.email)}&gt;</span></span>
      ${
        ca.locked
          ? `<span style="font-size:.75rem;color:var(--text-secondary);white-space:nowrap;">Lab Director</span>`
          : `<button type="button" class="btn btn-ghost btn-sm ca-remove" data-idx="${idx}" style="padding:1px 6px;color:#ef4444;">×</button>`
      }
    </div>`
    )
    .join("");

  list.querySelectorAll(".ca-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = parseInt(btn.dataset.idx, 10);
      selectedCoAuthors.splice(idx, 1);
      renderCoAuthorTags();
      renderMemberPicker();
    });
  });
}

/**
 * Collects the current co-author selection and maps it to the API payload
 * format expected by the backend ({@code user_id}, {@code name},
 * {@code email}).
 *
 * @returns {Array<{user_id: string|null, name: string, email: string}>}
 *   Array of co-author objects ready to be sent to the API.
 */
function collectCoAuthors() {
  return selectedCoAuthors.map((ca) => ({
    user_id: ca.user_id ?? null,
    name: ca.name,
    email: ca.email,
  }));
}

// ── Resubmit-only UI chrome (banner, AI rec button, feedback PDF input) ───
/**
 * Lazily creates and returns the resubmit-only UI chrome container (version
 * banner, AI venue recommendation button, and feedback PDF file input). The
 * container is inserted at the top of the submission form on first call and
 * returned on subsequent calls without re-creating it. Event listeners for the
 * AI recommendation button and the file input change are attached once.
 *
 * @returns {HTMLElement|null} The resubmit extras wrapper element, or null if
 *   the form element cannot be found in the DOM.
 */
function ensureResubmitChrome() {
  const form = document.getElementById("submit-paper-form");
  if (!form) return null;
  let wrap = document.getElementById("sp-resubmit-extras");
  if (wrap) return wrap;

  wrap = document.createElement("div");
  wrap.id = "sp-resubmit-extras";
  wrap.className = "hidden";
  wrap.style.cssText = "margin-bottom:14px;";
  wrap.innerHTML = `
    <div id="sp-resubmit-banner" class="form-success" style="margin-bottom:14px;">
      Resubmitting — version will be bumped to <strong id="sp-resubmit-next-version"></strong>. Please pick a different venue.
    </div>
    <div class="form-row" style="grid-template-columns:1fr 1fr;gap:12px;">
      <div class="form-field">
        <span class="form-label">AI Venue Recommendation</span>
        <button type="button" id="sp-ai-rec-btn" class="btn btn-secondary" style="width:auto;">✨ Suggest venues</button>
        <div id="sp-ai-rec-results" class="hidden" style="margin-top:10px;"></div>
      </div>
      <div class="form-field">
        <span class="form-label">Venue revision/rejection feedback</span>
        <input type="file" id="sp-feedback-pdf" accept="application/pdf" />
        <span id="sp-feedback-pdf-info" style="font-size:.78rem;color:var(--text-secondary);margin-top:4px;display:block;"></span>
      </div>
    </div>
  `;
  // Insert at top of form
  form.insertBefore(wrap, form.firstChild);

  document.getElementById("sp-ai-rec-btn")?.addEventListener("click", handleAiRecommend);

  document.getElementById("sp-feedback-pdf")?.addEventListener("change", (e) => {
    const file = e.target.files?.[0] || null;
    pendingFeedbackFile = file;
    const info = document.getElementById("sp-feedback-pdf-info");
    if (info) info.textContent = file ? `Selected: ${file.name}` : "";
  });

  return wrap;
}

/**
 * Shows or hides the resubmit-only chrome and updates its version label and
 * the submit button text to match the current mode. Calls
 * {@link ensureResubmitChrome} to guarantee the DOM elements exist before
 * toggling their visibility.
 *
 * @returns {void}
 */
function updateResubmitChrome() {
  const wrap = ensureResubmitChrome();
  if (!wrap) return;
  wrap.classList.toggle("hidden", !resubmitMode);
  const v = document.getElementById("sp-resubmit-next-version");
  if (v) v.textContent = resubmitNextVersion;
  const submitBtn = document.getElementById("sp-submit");
  if (submitBtn) submitBtn.textContent = resubmitMode ? "Resubmit Paper" : "Submit for Review";
}

// ── AI Venue Recommendation ──────────────────────────────────────────────────

/**
 * Renders a ranked list of AI venue recommendations into the given container
 * element. Each recommendation is displayed as a card with a medal emoji, the
 * venue name, the reasoning text, and a "Select" button that writes the venue
 * ID into the venue dropdown and collapses the recommendations panel.
 *
 * @param {Array<{venue_id: string, name: string, reason: string}>} recs - Ranked recommendations.
 * @param {HTMLElement} container - The DOM element to render the recommendations into.
 * @returns {void}
 */
function _renderRecs(recs, container) {
  if (!recs.length) {
    container.innerHTML = `<p style="color:var(--text-secondary);font-size:.82rem;">No venues available to recommend.</p>`;
    container.classList.remove("hidden");
    return;
  }
  const medals = ["🥇", "🥈", "🥉"];
  container.innerHTML = recs
    .map(
      (r, i) => `
    <div style="display:flex;align-items:flex-start;gap:10px;padding:10px 12px;background:var(--bg-page);border:1px solid var(--border-subtle);border-radius:8px;margin-bottom:8px;">
      <span style="font-size:1.1rem;min-width:22px;">${medals[i] || "▸"}</span>
      <div style="flex:1;min-width:0;">
        <div style="font-weight:600;font-size:.87rem;">${escHtml(r.name)}</div>
        <div style="font-size:.8rem;color:var(--text-secondary);margin-top:2px;">${escHtml(r.reason)}</div>
      </div>
      <button type="button" class="btn btn-ghost btn-sm ai-rec-select" data-venue-id="${escAttr(r.venue_id)}" style="white-space:nowrap;font-size:.8rem;">Select</button>
    </div>`
    )
    .join("");
  container.classList.remove("hidden");
  container.querySelectorAll(".ai-rec-select").forEach((selectBtn) => {
    selectBtn.addEventListener("click", () => {
      const venueSelect = document.getElementById("sp-venue");
      if (venueSelect) venueSelect.value = selectBtn.dataset.venueId;
      container.classList.add("hidden");
    });
  });
}

/**
 * Produces a locally-ranked list of up to three venue recommendations by
 * scoring each venue against the paper's title, abstract, subject area, and
 * keywords using simple word-overlap counting. Used as a fallback when the AI
 * agent is unreachable or returns an empty response.
 *
 * @param {Array<{venue_id: string|number, name: string, type?: string}>} venues - Available venues.
 * @param {Object} paper - Paper metadata used for scoring.
 * @param {string|null} paper.title - Paper title.
 * @param {string|null} paper.abstract - Paper abstract.
 * @param {string|null} paper.subject_area - Subject area.
 * @param {string[]} [paper.keywords=[]] - Keyword list.
 * @returns {Array<{venue_id: string, name: string, reason: string}>}
 *   Up to three ranked venue recommendations with a human-readable reason.
 */
function _localRankVenues(venues, { title, abstract, subject_area, keywords }) {
  const haystack = [title, abstract, subject_area, ...(keywords || [])]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  const scored = venues.map((v) => {
    const needle = `${v.name} ${v.type || ""}`.toLowerCase();
    const words = needle.split(/\W+/).filter((w) => w.length > 2);
    const score = words.reduce((s, w) => s + (haystack.includes(w) ? 1 : 0), 0);
    return { venue_id: String(v.venue_id), name: v.name, score };
  });

  scored.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  return scored.slice(0, 3).map((v) => ({
    venue_id: v.venue_id,
    name: v.name,
    reason: v.score > 0
      ? "Matches keywords or subject area in the paper details."
      : "Listed in your lab — consider checking its scope.",
  }));
}

/**
 * Handles a click on the "Suggest venues" button. Reads the current form
 * values, calls the AI agent's venue-recommendation endpoint, and renders the
 * results. Falls back to local keyword-based ranking if the agent is
 * unreachable or returns an empty list. Manages the button's disabled state
 * and loading text throughout the async operation.
 *
 * @async
 * @returns {Promise<void>}
 */
async function handleAiRecommend() {
  const btn = document.getElementById("sp-ai-rec-btn");
  const resultsEl = document.getElementById("sp-ai-rec-results");
  if (!btn) return;

  btn.disabled = true;
  btn.textContent = "Analyzing…";

  try {
    const venues = (venuesCache || []).filter((v) => {
      if (!resubmitExcludeVenueId) return true;
      return String(v.venue_id) !== String(resubmitExcludeVenueId);
    });

    if (!venues.length) {
      if (resultsEl) {
        resultsEl.innerHTML = `<p style="color:var(--text-secondary);font-size:.82rem;">No venues available to recommend.</p>`;
        resultsEl.classList.remove("hidden");
      }
      return;
    }

    const title = document.getElementById("sp-title")?.value.trim() || null;
    const abstract = document.getElementById("sp-desc")?.value.trim() || null;
    const subject_area = document.getElementById("sp-subject")?.value.trim() || null;
    const keywordsRaw = document.getElementById("sp-keywords")?.value.trim() || "";
    const keywords = keywordsRaw ? keywordsRaw.split(",").map((k) => k.trim()).filter(Boolean) : [];

    const resp = await fetch(`${_AGENT_BASE}/api/v1/venue-recommend`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        abstract,
        subject_area,
        keywords,
        venues: venues.map((v) => ({
          venue_id: String(v.venue_id),
          name: v.name,
          type: v.type || null,
          link: v.link || null,
        })),
      }),
    });

    if (!resp.ok) throw new Error(`Agent responded with ${resp.status}`);
    const data = await resp.json();
    let recs = data.recommendations || [];

    if (!resultsEl) return;

    if (!recs.length) {
      // AI service unavailable or returned nothing — rank locally
      recs = _localRankVenues(venues, { title, abstract, subject_area, keywords });
    }

    if (resultsEl) _renderRecs(recs, resultsEl);
  } catch {
    // Agent unreachable — fall back to local ranking
    const resultsDiv = document.getElementById("sp-ai-rec-results");
    if (!resultsDiv) return;
    try {
      const venues = (venuesCache || []).filter((v) => {
        if (!resubmitExcludeVenueId) return true;
        return String(v.venue_id) !== String(resubmitExcludeVenueId);
      });
      const title = document.getElementById("sp-title")?.value.trim() || null;
      const abstract = document.getElementById("sp-desc")?.value.trim() || null;
      const subject_area = document.getElementById("sp-subject")?.value.trim() || null;
      const keywordsRaw = document.getElementById("sp-keywords")?.value.trim() || "";
      const keywords = keywordsRaw ? keywordsRaw.split(",").map((k) => k.trim()).filter(Boolean) : [];
      const recs = _localRankVenues(venues, { title, abstract, subject_area, keywords });
      _renderRecs(recs, resultsDiv);
    } catch {
      resultsDiv.innerHTML = `<p style="color:var(--color-error,#e53);font-size:.82rem;">Could not generate recommendations.</p>`;
      resultsDiv.classList.remove("hidden");
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ Suggest venues";
  }
}

// ── Form wiring ─────────────────────────────────────────────────────────────

/**
 * Wires all event listeners on the submission form exactly once. Inserts the
 * dynamic member picker wrapper element into the DOM adjacent to the co-authors
 * list, hides the static add button if it exists outside the picker wrapper,
 * registers the Overleaf URL blur handler for metadata auto-fill, and attaches
 * the form submit handler. Also ensures the resubmit chrome container exists
 * and renders the initial (empty) co-author tag list.
 *
 * @returns {void}
 */
function wireForm() {
  const coauthorsEl = document.getElementById("sp-coauthors");
  if (coauthorsEl && !document.getElementById("sp-member-picker-wrap")) {
    const wrap = document.createElement("div");
    wrap.id = "sp-member-picker-wrap";
    wrap.style.cssText = "display:flex;gap:6px;align-items:center;margin-bottom:6px;";
    coauthorsEl.parentElement.insertBefore(wrap, coauthorsEl);
  }

  const staticAddBtn = document.getElementById("sp-coauthor-add");
  if (staticAddBtn && !staticAddBtn.closest("#sp-member-picker-wrap")) {
    staticAddBtn.style.display = "none";
  }

  document.getElementById("sp-overleaf")?.addEventListener("blur", fetchFromOverleaf);

  const form = document.getElementById("submit-paper-form");
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleSave();
  });

  ensureResubmitChrome();
  renderCoAuthorTags();
}

/**
 * Triggered when the Overleaf URL input loses focus. Validates the URL format,
 * then calls the agent's quick-metadata endpoint to auto-fill the title,
 * abstract, subject area, and author fields if they are currently empty.
 * Displays a status message indicating how many fields were filled. Silently
 * clears the status on network errors so the user can fill fields manually.
 *
 * @async
 * @returns {Promise<void>}
 */
async function fetchFromOverleaf() {
  const urlInput = document.getElementById("sp-overleaf");
  const url = urlInput?.value.trim();
  if (!url) return;
  if (!OVERLEAF_PROJECT_URL_RE.test(url)) {
    setFetchStatus(
      "Must be a valid Overleaf link.",
      "var(--color-error, #e53)"
    );
    return;
  }

  if (urlInput) urlInput.disabled = true;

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
      selectedCoAuthors = selectedCoAuthors.filter((c) => c.locked);
      for (const author of meta.authors) {
        const name = typeof author === "object" ? (author.name || "") : String(author);
        const email = typeof author === "object" ? (author.email || "") : "";
        if (!name.trim()) continue;
        if (selectedCoAuthors.some((c) => c.name === name.trim() && c.email === email.trim())) continue;
        selectedCoAuthors.push({
          user_id: null,
          name: name.trim(),
          email: email.trim(),
        });
      }
      renderCoAuthorTags();
      renderMemberPicker();
      filled++;
    }

    setFetchStatus(
      filled ? `Filled ${filled} field${filled !== 1 ? "s" : ""} from Overleaf. Review and edit as needed.`
             : "No metadata found — fill the fields manually.",
      filled ? "var(--color-success, #16a34a)" : "var(--text-secondary)"
    );
  } catch {
    setFetchStatus("", "");
  } finally {
    if (urlInput) urlInput.disabled = false;
  }
}

/**
 * Updates the Overleaf metadata fetch status indicator element with the given
 * message and colour. Passing empty strings clears and hides the indicator.
 *
 * @param {string} msg - Status message text to display (empty to hide).
 * @param {string} color - CSS colour value for the status text.
 * @returns {void}
 */
function setFetchStatus(msg, color) {
  const el = document.getElementById("sp-fetch-status");
  if (!el) return;
  el.textContent = "";
  el.style.display = "none";
}

/**
 * Reads and validates the submission form fields, returning the API payload
 * object. Throws an {@link Error} with a user-facing message when required
 * fields are missing or invalid (e.g. missing Overleaf link, malformed URL,
 * or resubmit with the same excluded venue).
 *
 * @throws {Error} When validation fails.
 * @returns {{
 *   title: string|null,
 *   overleaf_link: string,
 *   short_description: string|null,
 *   subject_area: string|null,
 *   keywords: string[]|null,
 *   venue_id: string|null,
 *   use_ai: boolean,
 *   co_authors: Array<{user_id: string|null, name: string, email: string}>
 * }} The validated form payload ready to be sent to the API.
 */
function readFormPayload() {
  const title = document.getElementById("sp-title")?.value.trim() || null;

  const overleaf_link = document.getElementById("sp-overleaf").value.trim();
  if (!overleaf_link) throw new Error("Overleaf link is required");
  if (!OVERLEAF_PROJECT_URL_RE.test(overleaf_link)) {
    throw new Error("Please enter a valid Overleaf link");
  }

  const keywordsRaw = document.getElementById("sp-keywords").value.trim();
  const venueId = document.getElementById("sp-venue").value || null;

  if (
    resubmitMode &&
    resubmitExcludeVenueId &&
    venueId &&
    String(venueId) === String(resubmitExcludeVenueId)
  ) {
    throw new Error("Please pick a different venue from the one that rejected the paper.");
  }

  return {
    title,
    overleaf_link,
    short_description: document.getElementById("sp-desc").value.trim() || null,
    subject_area: document.getElementById("sp-subject").value.trim() || null,
    keywords: keywordsRaw
      ? keywordsRaw
          .split(",")
          .map((k) => k.trim())
          .filter(Boolean)
      : null,
    venue_id: venueId,
    use_ai: false,
    co_authors: collectCoAuthors(),
  };
}

/**
 * Handles the form submit event. Validates the form via {@link readFormPayload},
 * then either resubmits an existing paper (resubmit mode) or creates a new one
 * and advances it to {@code pending_coordinator_approval}. Uploads the optional
 * feedback PDF after a successful resubmission. Dispatches a
 * {@code papers-updated} custom event on success and resets the form.
 *
 * @async
 * @returns {Promise<void>}
 */
async function handleSave() {
  clearMessages();
  const btn = document.getElementById("sp-submit");

  let payload;
  try {
    payload = readFormPayload();
  } catch (err) {
    showError(err.message);
    return;
  }

  setLoading(btn, true);
  try {
    if (resubmitMode && resubmitPaperId) {
      const resubmitPayload = {
        title: payload.title,
        overleaf_link: payload.overleaf_link,
        short_description: payload.short_description,
        subject_area: payload.subject_area,
        keywords: payload.keywords,
        venue_id: payload.venue_id,
        co_authors: payload.co_authors,
      };
      const updated = await resubmitPaper(resubmitPaperId, resubmitPayload);
      if (pendingFeedbackFile) {
        try {
          await uploadFeedbackFile(updated.paper_id, pendingFeedbackFile);
        } catch (err) {
          showError(
            `Paper resubmitted, but feedback PDF upload failed: ${err.message || "unknown error"}`
          );
          // continue anyway — keep the resubmitted paper, surface notice
        }
      }
      // Resubmit endpoint already sets status to awaiting_assignment — no extra PATCH needed.
      showSuccess(
        `Paper resubmitted as ${updated.version}. Coordinator will assign new reviewers.`
      );
      exitResubmitMode();
      updateResubmitChrome();
    } else {
      const paper = await createPaper(payload);
      await updatePaperStatus(paper.paper_id, "pending_coordinator_approval");
      showSuccess("Paper submitted for coordinator approval.");
    }
    window.dispatchEvent(new CustomEvent("papers-updated"));
    resetForm();
  } catch (err) {
    showError(err.message || "Could not save the paper.");
  } finally {
    setLoading(btn, false);
  }
}

/**
 * Resets the submission form to its initial blank state. Clears the native
 * form reset, empties the co-author and feedback-file state variables, and
 * re-renders the co-author tag list and member picker to reflect the empty
 * selection.
 *
 * @returns {void}
 */
function resetForm() {
  document.getElementById("submit-paper-form")?.reset();
  selectedCoAuthors = [];
  pendingFeedbackFile = null;
  const info = document.getElementById("sp-feedback-pdf-info");
  if (info) info.textContent = "";
  renderCoAuthorTags();
  renderMemberPicker();
  setFetchStatus("", "");
}

// ── UI helpers ──────────────────────────────────────────────────────────────

/**
 * Displays an error message in the submission form's error banner.
 *
 * @param {string} msg - The error message to display.
 * @returns {void}
 */
function showError(msg) {
  const el = document.getElementById("submit-paper-error");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}

/**
 * Displays a success message in the submission form's success banner.
 *
 * @param {string} msg - The success message to display.
 * @returns {void}
 */
function showSuccess(msg) {
  const el = document.getElementById("submit-paper-success");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}

/**
 * Hides both the error and success message banners on the submission form.
 * Called before each save attempt to clear stale feedback.
 *
 * @returns {void}
 */
function clearMessages() {
  document.getElementById("submit-paper-error")?.classList.add("hidden");
  document.getElementById("submit-paper-success")?.classList.add("hidden");
}

/**
 * Enables or disables the given button element to prevent double-submission
 * while an async operation is in progress.
 *
 * @param {HTMLButtonElement|null} btn - The button element to update.
 * @param {boolean} loading - Whether to disable (true) or re-enable (false) the button.
 * @returns {void}
 */
function setLoading(btn, loading) {
  if (!btn) return;
  btn.disabled = loading;
}

/**
 * Sets the value of a form input element identified by its DOM ID.
 *
 * @param {string} id - The DOM element ID of the target input.
 * @param {string} value - The value to assign.
 * @returns {void}
 */
function setVal(id, value) {
  const el = document.getElementById(id);
  if (el) el.value = value;
}

/**
 * Escapes a string for safe insertion as HTML text content, preventing
 * cross-site scripting (XSS) via user-supplied data.
 *
 * @param {string|null|undefined} s - The raw string to escape.
 * @returns {string} HTML-escaped string.
 */
function escHtml(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

/**
 * Escapes a string for safe use inside an HTML attribute value by replacing
 * double-quote and less-than characters with their HTML entity equivalents.
 *
 * @param {string|null|undefined} s - The raw string to escape.
 * @returns {string} Attribute-safe escaped string.
 */
function escAttr(s) {
  return String(s ?? "")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}
