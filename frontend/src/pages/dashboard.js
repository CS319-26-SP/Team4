// ---------------------------------------------------------------------------
// dashboard.js — Full dashboard controller
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { clearToken } from "../services/auth.js";
import { toggleTheme, currentTheme } from "../components/theme.js";
import { getCurrentUser } from "../services/lab-api.js";
import { mountLabSwitcher } from "../components/lab-switcher.js";
import { initJoinLab } from "./join-lab.js";
import {
  createInvitation,
  createLabAIReviewSubmission,
  joinLabByCode,
  getMyLabs,
} from "../services/lab-api.js";
import { showPaperSubmission, prefillForResubmit } from "./paper-submission.js";
import { updatePaperStatus } from "./papers.js";
import { showAuthorVenues } from "./author-venue.js";
import { showPaperDetails } from "./paper-details.js";

// ── Inline AI Review (cards) ───────────────────────────────────────────────
const _AGENT_BASE = import.meta.env.VITE_AGENT_BASE ?? "http://localhost:8001";
const _cardPollers = {}; // paperId → intervalId

/**
 * Generates the localStorage key used to persist an AI review job for a paper card.
 *
 * @param {string} paperId - UUID of the paper.
 * @returns {string} The localStorage key string.
 */
function _aiJobKey(paperId) { return `ai_review_job_${paperId}`; }

/**
 * Updates the AI review status badge displayed on a paper card.
 *
 * @param {string} paperId - UUID of the paper whose badge should be updated.
 * @param {string} text - Text content to display inside the badge.
 * @param {"blue"|"green"|"red"} color - Semantic colour token for the badge style.
 * @returns {void}
 */
function _setCardStatus(paperId, text, color) {
  const badge = document.getElementById(`ai-badge-${paperId}`);
  if (!badge) return;
  const map = {
    blue:  "background:var(--color-info-bg,#eff6ff);color:var(--color-info,#2563eb);",
    green: "background:var(--color-success-bg,#f0fdf4);color:var(--color-success,#16a34a);",
    red:   "background:var(--color-error-bg,#fef2f2);color:var(--color-error,#dc2626);",
  };
  badge.style.cssText = `display:inline-flex;align-items:center;gap:5px;padding:3px 10px;` +
    `border-radius:20px;font-size:.78rem;font-weight:600;${map[color] || ""}margin-left:6px;`;
  badge.textContent = text;
}

/**
 * Clears an active polling interval for a paper's AI review job and removes
 * it from the pollers registry.
 *
 * @param {string} paperId - UUID of the paper whose poller should be stopped.
 * @returns {void}
 */
function _stopCardPoll(paperId) {
  if (_cardPollers[paperId]) { clearInterval(_cardPollers[paperId]); delete _cardPollers[paperId]; }
}

/**
 * Polls the agent API for the current status of an AI review job and updates
 * the corresponding card badge. Stops polling on terminal states (completed/failed).
 *
 * @param {string} paperId - UUID of the paper being reviewed.
 * @param {string} jobId - Agent job ID returned when the review was submitted.
 * @returns {Promise<void>}
 */
async function _pollCard(paperId, jobId) {
  try {
    const res = await fetch(`${_AGENT_BASE}/api/v1/jobs/${jobId}`);
    if (!res.ok) { _stopCardPoll(paperId); localStorage.removeItem(_aiJobKey(paperId)); _setCardStatus(paperId, "⚠ Failed", "red"); return; }
    const data = await res.json();
    const btn = document.getElementById(`ai-btn-${paperId}`);
    if (data.status === "queued") {
      const position = data.queue_position || data.progress?.queue_position;
      _setCardStatus(paperId, position ? `⏳ Queued (#${position})` : "⏳ Queued", "blue");
    }
    else if (data.status === "running") {
      const n = data.progress?.total_findings || 0;
      _setCardStatus(paperId, n ? `🔍 Reviewing (${n} findings)` : "🔍 Reviewing…", "blue");
    } else if (data.status === "completed") {
      _stopCardPoll(paperId); localStorage.removeItem(_aiJobKey(paperId));
      const posted = data.progress?.comments_posted || 0;
      _setCardStatus(paperId, `✅ Done · ${posted} comment${posted !== 1 ? "s" : ""}`, "green");
      if (btn) btn.disabled = false;
    } else if (data.status === "failed") {
      _stopCardPoll(paperId); localStorage.removeItem(_aiJobKey(paperId));
      _setCardStatus(paperId, "⚠ Failed", "red");
      if (btn) btn.disabled = false;
    }
  } catch { /* keep polling on network hiccup */ }
}

/**
 * Submits a new AI review job for a paper, stores the resulting job ID in
 * localStorage, and begins polling for status updates every 4 seconds.
 *
 * @param {string} paperId - UUID of the paper to review.
 * @param {string} overleafUrl - Overleaf project URL used by the agent to scrape source files.
 * @returns {Promise<void>}
 */
async function _triggerAiReview(paperId, overleafUrl) {
  _stopCardPoll(paperId);
  localStorage.removeItem(_aiJobKey(paperId));
  const btn = document.getElementById(`ai-btn-${paperId}`);
  if (btn) btn.disabled = true;
  _setCardStatus(paperId, "⏳ Starting…", "blue");
  try {
    const data = await createLabAIReviewSubmission({
      overleaf_url: overleafUrl,
      add_comments: true,
    });
    const jobId = data.job_id;
    if (!jobId) throw new Error("No job_id from agent");
    localStorage.setItem(_aiJobKey(paperId), jobId);
    _pollCard(paperId, jobId);
    _cardPollers[paperId] = setInterval(() => _pollCard(paperId, jobId), 4000);
  } catch (err) {
    _setCardStatus(paperId, err.message || "Review unavailable", "red");
    const btn2 = document.getElementById(`ai-btn-${paperId}`);
    if (btn2) btn2.disabled = false;
  }
}

/**
 * Resumes polling for an AI review job that was previously started and is
 * still in progress (i.e. its job ID is persisted in localStorage). Called
 * whenever a paper card is (re)rendered so in-flight jobs survive page
 * navigation.
 *
 * @param {string} paperId - UUID of the paper to check for an active job.
 * @returns {void}
 */
function _resumeCardJobIfActive(paperId) {
  const jobId = localStorage.getItem(_aiJobKey(paperId));
  if (!jobId) return;
  const btn = document.getElementById(`ai-btn-${paperId}`);
  if (btn) btn.disabled = true;
  _setCardStatus(paperId, "⏳ Resuming…", "blue");
  _pollCard(paperId, jobId);
  _cardPollers[paperId] = setInterval(() => _pollCard(paperId, jobId), 4000);
}
import {
  acceptAssignment,
  declineAssignment,
  submitReview,
  requestExtension,
  getEvaluationQuestions,
  getReviewersToEvaluate,
  submitEvaluation,
} from "../services/lab-api.js";
import { initQuiz } from "./game.js";
import { initWordle } from "./wordle.js";
import { initSettings } from "./settings.js";

let cachedData = null;
let allPapers = [];
let cachedUser = null;

// ── UI micro-interaction helpers ───────────────────────────────────────────

/**
 * Applies a staggered GSAP entrance animation to all matching child elements
 * inside a container. Silently no-ops when GSAP is not loaded.
 *
 * @param {Element} container - Parent DOM element whose children will be animated.
 * @param {string} [selector=".mp-card"] - CSS selector used to pick the items to animate.
 * @returns {void}
 */
function staggerItems(container, selector = ".mp-card") {
  if (!window.gsap) return;
  const items = container.querySelectorAll(selector);
  if (!items.length) return;
  gsap.from(items, {
    opacity: 0, y: 6, duration: 0.22, stagger: 0.04,
    ease: "power2.out", clearProps: "opacity,transform",
  });
}

/**
 * Replaces the stat-grid contents with four skeleton placeholder cards while
 * real data is being fetched from the API.
 *
 * @returns {void}
 */
function showStatSkeletons() {
  const grid = document.getElementById("stat-grid");
  if (!grid) return;
  grid.innerHTML = Array(4).fill(0).map(() => `
    <div class="stat-card stat-card-skeleton">
      <span class="skeleton sk-icon"></span>
      <span class="skeleton sk-label"></span>
      <span class="skeleton sk-value"></span>
    </div>`).join("");
}

/**
 * Replaces the activity-list contents with four skeleton placeholder rows
 * while real activity data is being fetched from the API.
 *
 * @returns {void}
 */
function showActivitySkeletons() {
  const list = document.getElementById("activity-list");
  if (!list) return;
  list.innerHTML = Array(4).fill(0).map(() => `
    <div class="activity-item-skeleton">
      <span class="skeleton sk-dot"></span>
      <div class="sk-body">
        <span class="skeleton sk-line1"></span>
        <span class="skeleton sk-line2"></span>
      </div>
      <span class="skeleton sk-time"></span>
    </div>`).join("");
}

/**
 * Event handler for the custom "papers-updated" window event. Re-fetches
 * dashboard data, re-renders the papers table, and navigates to the papers
 * section.
 *
 * @returns {Promise<void>}
 */
async function _onPapersUpdated() {
  try {
    const data = await apiRequest("/dashboard");
    cachedData = data;
    renderPapersTable(data.papers, data.member_type);
  } catch {
    // keep existing render if refetch fails
  }
  navigateToSection("papers");
}

// ── Public entry point ─────────────────────────────────────────────────────

/**
 * Main entry point for the member dashboard. Fetches the authenticated user,
 * shows the dashboard page, populates user info, wires all navigation and
 * interaction handlers, then loads and renders dashboard data.
 *
 * @param {Function} onLogout - Callback invoked when the user clicks "Logout".
 * @param {Function} onSwitchLab - Callback invoked when the user switches active lab.
 * @returns {Promise<void>}
 */
export async function showDashboard(onLogout, onSwitchLab) {
  let user;
  try {
    user = await getCurrentUser();
    cachedUser = user;
  } catch {
    clearToken();
    return;
  }
  // Show dashboard, hide other pages
  document.getElementById("welcome-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");
  document.getElementById("select-lab-page")?.classList.add("hidden");
  document.getElementById("lab-director-page")?.classList.add("hidden");
  document.getElementById("dashboard-page")?.classList.remove("hidden");

  populateUserInfo(user);
  populateDashTopbarLab();

  // Sync active lab's member_type from API so guest restrictions are always up-to-date
  try {
    const { labs } = await getMyLabs();
    const activeLabId = localStorage.getItem("active_lab_id");
    const activeLab = labs?.find((l) => l.lab_id === activeLabId);
    if (activeLab) {
      localStorage.setItem("active_lab_member_type", activeLab.member_type || "member");
    }
  } catch {
    /* non-critical, fall back to stored value */
  }

  showRoleSidebar(user);
  initSidebarNav();
  initPopStateNav();
  document
    .querySelector("#dashboard-page .sidebar-logo")
    ?.addEventListener("click", () => navigateToSection("overview"));
  window.removeEventListener("papers-updated", _onPapersUpdated);
  window.addEventListener("papers-updated", _onPapersUpdated);
  initSidebarToggle();
  initDashThemeToggle();
  wireLogout(onLogout);
  wireDashSwitchLab(onSwitchLab);
  initProfileDropdown(user, onSwitchLab);
  initJoinLab(user);

  // Reset state from any prior session BEFORE fetching, so a stale render
  // never bleeds across users (e.g. user A logs out, user B logs in without
  // a page refresh and the SPA still has user A's papers in module memory
  // and DOM).
  cachedData = null;
  allPapers = [];

  // Show skeletons while data loads
  showStatSkeletons();
  showActivitySkeletons();

  // Load dashboard data from API
  try {
    cachedData = await apiRequest("/dashboard");
    // Re-run sidebar visibility now that we have member_type from API
    showRoleSidebar(user);
    renderOverview(cachedData, user);
    renderPapersTable(cachedData.papers, cachedData.member_type);
  } catch {
    // No active lab (or unauthorized) — render an empty state so leftover
    // DOM from a previous user doesn't surface.
    renderOverview(null, user);
    renderPapersTable([], "member");
  }
}

// ── User info ──────────────────────────────────────────────────────────────

/**
 * Populates the dashboard topbar and sidebar with the authenticated user's
 * display name, initials avatar, and active lab name.
 *
 * @param {{ full_name?: string, email: string }} user - Authenticated user object.
 * @returns {void}
 */
function populateUserInfo(user) {
  const displayName = user.full_name || user.email;
  const initials = displayName
    .split(" ")
    .map((w) => w[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);

  setText("dash-user-name", displayName);
  setText("dash-greeting", displayName.split(" ")[0]);
  setText("dash-avatar", initials);

  const labName = localStorage.getItem("active_lab_name");
  setText("dash-lab-name", labName || "R2R");
}

/**
 * Populates the dashboard topbar with the active lab name and the user's
 * role label (Lab Coordinator or Author) derived from localStorage.
 *
 * @returns {void}
 */
function populateDashTopbarLab() {
  const labName = localStorage.getItem("active_lab_name") || "Lab";
  const isDir = localStorage.getItem("active_lab_is_director") === "1";
  const role = isDir ? "Lab Coordinator" : "Author";
  setText("dash-topbar-lab", labName);
  setText("dash-topbar-role", role);
}

/**
 * No-op placeholder that previously wired the lab-switcher button. The
 * lab switcher is now embedded inside the profile dropdown, so this function
 * is intentionally empty.
 *
 * @param {Function} onSwitchLab - Callback for lab switch (unused).
 * @returns {void}
 */
function wireDashSwitchLab(onSwitchLab) {
  // lab switcher is now embedded inside the profile dropdown
}

// ── Profile dropdown ────────────────────────────────────────────────────────
let _profileDropdownAbort = null;

/**
 * Initialises the profile dropdown button. Clones the button to clear stale
 * event listeners from previous lab switches, then attaches a click handler
 * that renders the dropdown contents and toggles its visibility. Registers a
 * document-level click listener (via AbortController) to close the dropdown
 * when the user clicks outside of it.
 *
 * @param {{ full_name?: string, email: string, labs?: Array, is_system_admin?: boolean }} user - Authenticated user object.
 * @param {Function} onSwitchLab - Callback invoked when the user switches active lab.
 * @returns {void}
 */
function initProfileDropdown(user, onSwitchLab) {
  const btn = document.getElementById("dash-profile-btn");
  const dropdown = document.getElementById("dash-profile-dropdown");
  if (!btn || !dropdown) return;

  // Clone button to clear stale listeners from previous lab switches
  const newBtn = btn.cloneNode(true);
  btn.parentNode.replaceChild(newBtn, btn);

  const isDirector = localStorage.getItem("active_lab_is_director") === "1";
  const labName = localStorage.getItem("active_lab_name") || "—";

  newBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const isOpen = !dropdown.classList.contains("hidden");
    if (isOpen) {
      dropdown.classList.add("hidden");
      return;
    }
    renderProfileDropdown(dropdown, user, isDirector, labName, onSwitchLab);
    dropdown.classList.remove("hidden");
  });

  // Abort previous document listener before adding a new one
  if (_profileDropdownAbort) _profileDropdownAbort.abort();
  _profileDropdownAbort = new AbortController();
  document.addEventListener(
    "click",
    (e) => {
      if (!dropdown.contains(e.target) && e.target !== newBtn) {
        dropdown.classList.add("hidden");
      }
    },
    { signal: _profileDropdownAbort.signal }
  );
}

/**
 * Renders the inner HTML of the profile dropdown with role-appropriate
 * content. Directors see a lab switcher and an invite-code generator;
 * non-directors see a lab switcher and a join-by-code form.
 *
 * @param {HTMLElement} dropdown - The dropdown container element to populate.
 * @param {{ full_name?: string, email: string, labs?: Array }} user - Authenticated user object.
 * @param {boolean} isDirector - Whether the user is a director of the active lab.
 * @param {string} labName - Display name of the currently active lab.
 * @param {Function} onSwitchLab - Callback invoked when the user switches active lab.
 * @returns {void}
 */
function renderProfileDropdown(dropdown, user, isDirector, labName, onSwitchLab) {
  const labs = user.labs || [];

  if (isDirector) {
    const activeLabId = localStorage.getItem("active_lab_id");
    const labsDir = user.labs || [];
    const labItemsDir = labsDir.length
      ? labsDir
          .map((l) => {
            const isActive = l.lab_id === activeLabId;
            const role = l.is_director
              ? "Coordinator"
              : l.member_type === "guest"
                ? "Guest"
                : "Member";
            return `<button class="pdd-lab-item pdd-lab-btn ${isActive ? "active" : ""}" data-lab-id="${l.lab_id}" data-lab-name="${escapeHtml(l.name || "")}" data-is-dir="${l.is_director ? "1" : "0"}" data-member-type="${l.member_type || "member"}">
            <span class="pdd-lab-dot"></span>
            <span class="pdd-lab-text">
              <span class="pdd-lab-item-name">${escapeHtml(l.name || "Unnamed lab")}</span>
              <span class="pdd-lab-item-role">${role}${isActive ? " · current" : ""}</span>
            </span>
          </button>`;
          })
          .join("")
      : `<div class="pdd-empty">No labs.</div>`;

    const displayName = user.full_name || user.email;
    const initials = displayName
      .split(" ")
      .map((w) => w[0])
      .join("")
      .toUpperCase()
      .slice(0, 2);

    dropdown.innerHTML = `
      <div class="pdd-header pdd-header-user">
        <div class="pdd-avatar">${escapeHtml(initials)}</div>
        <div class="pdd-user-info">
          <div class="pdd-user-name">${escapeHtml(displayName)}</div>
          <div class="pdd-user-meta">
            <span class="pdd-role-badge">Coordinator</span>
            <span class="pdd-dot">·</span>
            <span class="pdd-lab-chip">${escapeHtml(labName)}</span>
          </div>
        </div>
      </div>
      <div class="pdd-divider"></div>
      <div class="pdd-section-title">My Labs</div>
      <div class="pdd-labs-list">${labItemsDir}</div>
      <div class="pdd-divider"></div>
      <div class="pdd-section-title">Invite Members to ${escapeHtml(labName)}</div>
      <div class="pdd-invite-wrap">
        <button id="pdd-gen-code-btn" class="btn btn-primary pdd-btn">
          <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="margin-right:6px;flex-shrink:0;"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>
          Generate Invite Code
        </button>
      </div>
      <div id="pdd-invite-result" class="pdd-invite-result hidden"></div>
    `;

    dropdown.querySelectorAll(".pdd-lab-btn").forEach((el) => {
      el.addEventListener("click", () => {
        localStorage.setItem("active_lab_id", el.dataset.labId);
        localStorage.setItem("active_lab_name", el.dataset.labName);
        localStorage.setItem("active_lab_is_director", el.dataset.isDir);
        localStorage.setItem("active_lab_member_type", el.dataset.memberType || "member");
        dropdown.classList.add("hidden");
        if (onSwitchLab) onSwitchLab();
      });
    });

    document.getElementById("pdd-gen-code-btn")?.addEventListener("click", async () => {
      const btn = document.getElementById("pdd-gen-code-btn");
      const result = document.getElementById("pdd-invite-result");
      btn.disabled = true;
      btn.textContent = "Generating...";
      try {
        const inv = await createInvitation({ max_uses: 10, expires_in_days: 7 });
        result.classList.remove("hidden");
        result.innerHTML = `
          <div class="pdd-code-row">
            <span class="pdd-code">${escapeHtml(inv.code || inv.token || "—")}</span>
            <button class="pdd-copy-btn" data-val="${escapeHtml(inv.code || inv.token || "")}">Copy</button>
          </div>
          <div class="pdd-code-note">Valid 7 days · max 10 uses</div>
        `;
        result.querySelector(".pdd-copy-btn")?.addEventListener("click", (e) => {
          navigator.clipboard.writeText(e.target.dataset.val);
          e.target.textContent = "Copied!";
          setTimeout(() => {
            e.target.textContent = "Copy";
          }, 2000);
        });
      } catch (err) {
        result.classList.remove("hidden");
        result.innerHTML = `<div class="pdd-error">${escapeHtml(err.message || "Failed to generate code")}</div>`;
      } finally {
        btn.disabled = false;
        btn.textContent = "Generate Invite Code";
      }
    });
  } else {
    // Author view
    const activeLabId = localStorage.getItem("active_lab_id");
    const labItems = labs.length
      ? labs
          .map((l) => {
            const isActive = l.lab_id === activeLabId;
            const role = l.is_director
              ? "Coordinator"
              : l.member_type === "guest"
                ? "Guest"
                : "Member";
            return `<button class="pdd-lab-item pdd-lab-btn ${isActive ? "active" : ""}" data-lab-id="${l.lab_id}" data-lab-name="${escapeHtml(l.name || "")}" data-is-dir="${l.is_director ? "1" : "0"}" data-member-type="${l.member_type || "member"}">
            <span class="pdd-lab-dot"></span>
            <span class="pdd-lab-text">
              <span class="pdd-lab-item-name">${escapeHtml(l.name || "Unnamed lab")}</span>
              <span class="pdd-lab-item-role">${role}${isActive ? " · current" : ""}</span>
            </span>
          </button>`;
          })
          .join("")
      : `<div class="pdd-empty">No labs joined yet.</div>`;

    const authorDisplayName = user.full_name || user.email;
    const authorInitials = authorDisplayName
      .split(" ")
      .map((w) => w[0])
      .join("")
      .toUpperCase()
      .slice(0, 2);
    const activeLabChip = labs.find((l) => l.lab_id === activeLabId)?.name || labName || "—";

    dropdown.innerHTML = `
      <div class="pdd-header pdd-header-user">
        <div class="pdd-avatar">${escapeHtml(authorInitials)}</div>
        <div class="pdd-user-info">
          <div class="pdd-user-name">${escapeHtml(authorDisplayName)}</div>
          <div class="pdd-user-meta">
            <span class="pdd-role-badge pdd-role-author">Author</span>
            <span class="pdd-dot">·</span>
            <span class="pdd-lab-chip">${escapeHtml(activeLabChip)}</span>
          </div>
        </div>
      </div>
      <div class="pdd-divider"></div>
      <div class="pdd-section-title">My Labs</div>
      <div class="pdd-labs-list">${labItems}</div>
      <div class="pdd-divider"></div>
      <div class="pdd-section-title">Join a Lab</div>
      <div class="pdd-join-wrap">
        <input id="pdd-join-code" class="ld-input pdd-join-input" placeholder="Enter invite code" />
        <button id="pdd-join-btn" class="btn btn-primary pdd-btn">Join</button>
      </div>
      <div id="pdd-join-result" class="pdd-invite-result hidden"></div>
    `;

    dropdown.querySelectorAll(".pdd-lab-btn").forEach((el) => {
      el.addEventListener("click", () => {
        localStorage.setItem("active_lab_id", el.dataset.labId);
        localStorage.setItem("active_lab_name", el.dataset.labName);
        localStorage.setItem("active_lab_is_director", el.dataset.isDir);
        localStorage.setItem("active_lab_member_type", el.dataset.memberType || "member");
        dropdown.classList.add("hidden");
        if (onSwitchLab) onSwitchLab();
      });
    });

    document.getElementById("pdd-join-btn")?.addEventListener("click", async () => {
      const code = document.getElementById("pdd-join-code")?.value?.trim();
      const result = document.getElementById("pdd-join-result");
      const joinBtn = document.getElementById("pdd-join-btn");
      if (!code) return;
      joinBtn.disabled = true;
      result.classList.add("hidden");
      try {
        await joinLabByCode(code);
        result.classList.remove("hidden");
        result.innerHTML = `<div class="pdd-success">Joined successfully!</div>`;
        setTimeout(() => {
          dropdown.classList.add("hidden");
          location.reload();
        }, 1200);
      } catch (err) {
        result.classList.remove("hidden");
        result.innerHTML = `<div class="pdd-error">${escapeHtml(err.message || "Invalid code")}</div>`;
        joinBtn.disabled = false;
      }
    });
  }
}

// ── Role-based sidebar items ───────────────────────────────────────────────

/**
 * Shows or hides role-specific sidebar navigation items based on the
 * authenticated user's roles (system admin, lab director, guest).
 *
 * @param {{ is_system_admin?: boolean }} user - Authenticated user object.
 * @returns {void}
 */
function showRoleSidebar(user) {
  document.querySelectorAll("[class*='sidebar-role-']").forEach((el) => el.classList.add("hidden"));

  const isDirector = localStorage.getItem("active_lab_is_director") === "1";
  const isGuest =
    (cachedData?.member_type || localStorage.getItem("active_lab_member_type")) === "guest";

  if (isDirector) {
    document
      .querySelectorAll(".sidebar-role-lab_director")
      .forEach((el) => el.classList.remove("hidden"));
  }
  if (user.is_system_admin) {
    document
      .querySelectorAll(".sidebar-role-system_admin")
      .forEach((el) => el.classList.remove("hidden"));
  }

  // Guests cannot submit papers — hide that nav item
  const submitEl = document.querySelector(".sidebar-link[data-section='submit-paper']");
  if (submitEl) {
    submitEl.closest("li")?.classList.toggle("hidden", isGuest);
    submitEl.classList.toggle("hidden", isGuest);
  }
}

// ── Sidebar navigation ─────────────────────────────────────────────────────

/**
 * Navigates the dashboard to the specified section. Updates the active
 * sidebar link, hides all other sections, shows the target section,
 * triggers any section-specific initialisation (e.g. paper submission,
 * venues, games, settings), and pushes or replaces the browser hash.
 *
 * @param {string} section - Section identifier (e.g. "overview", "papers", "game").
 * @param {{ pushHash?: boolean }} [options] - Navigation options.
 * @param {boolean} [options.pushHash=true] - When true, push a new history entry; otherwise replace.
 * @returns {void}
 */
function navigateToSection(section, { pushHash = true } = {}) {
  document
    .querySelectorAll(".sidebar-link[data-section]")
    .forEach((l) => l.classList.remove("active"));
  document.querySelector(`.sidebar-link[data-section="${section}"]`)?.classList.add("active");

  document.querySelectorAll(".dash-section").forEach((s) => s.classList.add("hidden"));
  const target = document.getElementById(`section-${section}`);
  if (target) {
    target.classList.remove("hidden");
    target.style.animation = "none";
    void target.offsetHeight;
    target.style.animation = "";
  }
  setText(
    "topbar-title",
    document.querySelector(`.sidebar-link[data-section="${section}"] span`)?.textContent ||
      "Overview"
  );

  if (section === "submit-paper") {
    if (localStorage.getItem("active_lab_member_type") === "guest") {
      navigateToSection("papers");
      return;
    }
    showPaperSubmission();
  } else if (section === "venues") showAuthorVenues();
  else if (section === "game") initGamesHub();
  else if (section === "settings") initSettings();

  apiRequest("/dashboard")
    .then((data) => {
      cachedData = data;
      if (section === "overview") {
        renderOverview(data, cachedUser);
        setTimeout(markAllActivitiesRead, 800);
      }
      renderPapersTable(data.papers, data.member_type);
    })
    .catch(() => {
      // No active lab / unauthorized — wipe any leftover paper rows so
      // they don't appear to belong to the current user.
      cachedData = null;
      renderPapersTable([], "member");
    });

  document.getElementById("dash-sidebar")?.classList.remove("open");

  if (pushHash) {
    history.pushState({ section }, "", `#/${section}`);
  } else {
    history.replaceState({ section }, "", `#/${section}`);
  }
}

/**
 * Attaches click listeners to all sidebar navigation links and restores the
 * active section from the URL hash on initial load (falling back to "papers").
 *
 * @returns {void}
 */
function initSidebarNav() {
  const links = document.querySelectorAll(".sidebar-link[data-section]");
  links.forEach((link) => {
    const clone = link.cloneNode(true);
    link.parentNode.replaceChild(clone, link);
    clone.addEventListener("click", () => navigateToSection(clone.dataset.section));
  });

  // Restore section from hash, or fall back to default
  const hash = window.location.hash.replace(/^#\//, "");
  const validSections = [
    "overview",
    "papers",
    "submit-paper",
    "venues",
    "game",
    "profile",
    "settings",
  ];
  const initial = validSections.includes(hash) ? hash : "papers";
  navigateToSection(initial, { pushHash: false });
}

let _popStateAbort = null;

/**
 * Registers a popstate listener so browser back/forward navigation updates
 * the visible dashboard section. Any previously registered listener is
 * aborted first to prevent duplicate handlers across lab switches.
 *
 * @returns {void}
 */
function initPopStateNav() {
  if (_popStateAbort) _popStateAbort.abort();
  _popStateAbort = new AbortController();
  const validSections = [
    "overview",
    "papers",
    "submit-paper",
    "venues",
    "game",
    "profile",
    "settings",
  ];
  window.addEventListener(
    "popstate",
    () => {
      if (document.getElementById("dashboard-page")?.classList.contains("hidden")) return;
      const hash = window.location.hash.replace(/^#\//, "");
      if (validSections.includes(hash)) navigateToSection(hash, { pushHash: false });
    },
    { signal: _popStateAbort.signal }
  );
}

/**
 * Wires the mobile sidebar toggle button to open/close the sidebar drawer.
 * The button is cloned to remove stale listeners from prior sessions.
 *
 * @returns {void}
 */
function initSidebarToggle() {
  const btn = document.getElementById("sidebar-toggle");
  const sidebar = document.getElementById("dash-sidebar");
  if (!btn || !sidebar) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);
  clone.addEventListener("click", () => {
    sidebar.classList.toggle("open");
    sidebar.classList.toggle("collapsed");
  });
}

/**
 * Wires the sidebar theme-toggle button and synchronises the sun/moon icon
 * visibility with the current theme. The button is cloned to remove stale
 * listeners from prior sessions.
 *
 * @returns {void}
 */
function initDashThemeToggle() {
  const btn = document.getElementById("sidebar-theme-toggle");
  if (!btn) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);

  /**
   * Syncs the sun and moon icon visibility to reflect the current theme.
   *
   * @returns {void}
   */
  function syncIcons() {
    const isDark = currentTheme() === "dark";
    document.getElementById("dash-icon-sun")?.classList.toggle("hidden", isDark);
    document.getElementById("dash-icon-moon")?.classList.toggle("hidden", !isDark);
  }
  syncIcons();

  clone.addEventListener("click", () => {
    toggleTheme();
    syncIcons();
    const settingsCheck = document.getElementById("settings-theme-check");
    if (settingsCheck) settingsCheck.checked = currentTheme() === "dark";
  });
}

// ── Logout ─────────────────────────────────────────────────────────────────

/**
 * Wires the logout button to invoke the provided callback. The button is
 * cloned to remove stale event listeners from prior sessions.
 *
 * @param {Function} onLogout - Callback to invoke when the user clicks "Logout".
 * @returns {void}
 */
function wireLogout(onLogout) {
  const logoutBtn = document.getElementById("logout-btn");
  if (!logoutBtn) return;
  const clone = logoutBtn.cloneNode(true);
  logoutBtn.parentNode.replaceChild(clone, logoutBtn);

  clone.addEventListener("click", () => {
    if (onLogout) onLogout();
  });
}

// ── Overview rendering ─────────────────────────────────────────────────────

/**
 * Renders the overview section with stat cards, competitive badges, admin
 * stats (if applicable), lab director stats (if applicable), and recent
 * activities.
 *
 * @param {Object|null} data - Dashboard API response, or null if unavailable.
 * @param {{ is_system_admin?: boolean }} user - Authenticated user object.
 * @returns {void}
 */
function renderOverview(data, user) {
  const stats = data?.stats || {};
  const isGuest = data?.member_type === "guest";

  // Competitive badges
  const badgeRow = document.getElementById("comp-badges-row");
  const badges = data?.badges || [];
  if (badgeRow) {
    if (!badges.length) {
      badgeRow.classList.add("hidden");
    } else {
      badgeRow.classList.remove("hidden");
      badgeRow.innerHTML = badges
        .map(
          (b) => `
        <div class="comp-badge-chip" data-tooltip="${escapeHtml(b.description || b.name)}">
          <span class="comp-badge-icon">${b.icon || "🏅"}</span>
          <span class="comp-badge-name">${escapeHtml(b.name)}</span>
        </div>`
        )
        .join("");
    }
  }

  // Stat cards
  const statGrid = document.getElementById("stat-grid");
  if (statGrid) {
    const cards = isGuest
      ? [
          { label: "Papers Authored", value: stats.total_papers_authored ?? 0, icon: "📄" },
          { label: "Accepted Papers", value: stats.accepted_papers ?? 0, icon: "🎉" },
        ]
      : [
          { label: "Papers Authored", value: stats.total_papers_authored ?? 0, icon: "📄" },
          { label: "Reviews Completed", value: stats.total_reviews_completed ?? 0, icon: "✅" },
          { label: "Reviewer Points", value: stats.reviewer_points?.toFixed(0) ?? "0", icon: "🏅" },
          { label: "Pending Reviews", value: stats.pending_assignments ?? 0, icon: "⏳" },
          { label: "Accepted Papers", value: stats.accepted_papers ?? 0, icon: "🎉" },
        ];
    statGrid.innerHTML = cards
      .map(
        (c) => `
      <div class="stat-card">
        <span class="stat-icon">${c.icon}</span>
        <span class="stat-label">${c.label}</span>
        <span class="stat-value">${c.value}</span>
      </div>
    `
      )
      .join("");
  }

  // Admin stats
  if (data?.admin_stats && user.is_system_admin) {
    const section = document.getElementById("admin-stats-section");
    const grid = document.getElementById("admin-stat-grid");
    if (section && grid) {
      section.classList.remove("hidden");
      const as = data.admin_stats;
      grid.innerHTML = [
        { label: "Total Users", value: as.total_users, icon: "👥" },
        { label: "Total Papers", value: as.total_papers, icon: "📚" },
        { label: "Total Labs", value: as.total_labs, icon: "🔬" },
        { label: "Total Reviews", value: as.total_reviews, icon: "📝" },
        { label: "Active Assignments", value: as.active_assignments, icon: "📋" },
        { label: "System Avg Score", value: as.avg_system_score?.toFixed(1) ?? "0.0", icon: "📊" },
      ]
        .map(
          (c) => `
        <div class="stat-card">
          <span class="stat-icon">${c.icon}</span>
          <span class="stat-label">${c.label}</span>
          <span class="stat-value">${c.value}</span>
        </div>
      `
        )
        .join("");
    }
  }

  // Lab director stats
  const isDirectorHere = localStorage.getItem("active_lab_is_director") === "1";
  if (data?.lab_stats && isDirectorHere) {
    const section = document.getElementById("lab-stats-section");
    const grid = document.getElementById("lab-stat-grid");
    const title = document.getElementById("lab-stats-title");
    if (section && grid) {
      section.classList.remove("hidden");
      if (title) title.textContent = `${data.lab_stats.lab_name} Overview`;
      const ls = data.lab_stats;
      grid.innerHTML = [
        { label: "Lab Members", value: ls.lab_member_count, icon: "👥" },
        { label: "Lab Papers", value: ls.lab_papers, icon: "📄" },
        { label: "Lab Reviews", value: ls.lab_reviews, icon: "📝" },
        { label: "Lab Avg Score", value: ls.lab_avg_score?.toFixed(1) ?? "0.0", icon: "📊" },
      ]
        .map(
          (c) => `
        <div class="stat-card">
          <span class="stat-icon">${c.icon}</span>
          <span class="stat-label">${c.label}</span>
          <span class="stat-value">${c.value}</span>
        </div>
      `
        )
        .join("");
    }
  }

  // Recent activities
  renderActivities(data?.recent_activities || []);
  updateSidebarBadges(data?.papers || []);
}

const NEGATIVE_ACTIVITY_TYPES = new Set(["extension_declined"]);
const POSITIVE_ACTIVITY_TYPES = new Set([
  "submission",
  "review",
  "extension_accepted",
  "status_change",
]);

/**
 * Returns the CSS class string for an activity timeline dot based on the
 * activity's semantic type.
 *
 * @param {string} type - Activity type identifier (e.g. "submission", "extension_declined").
 * @returns {string} CSS class string for the dot element.
 */
function getActivityDotClass(type) {
  if (NEGATIVE_ACTIVITY_TYPES.has(type)) return "activity-dot dot-negative";
  if (POSITIVE_ACTIVITY_TYPES.has(type)) return "activity-dot dot-positive";
  return `activity-dot ${type}`;
}

/**
 * Retrieves the set of activity keys that the user has already viewed,
 * persisted under "read_activities" in localStorage.
 *
 * @returns {Set<string>} Set of read activity key strings.
 */
function getReadActivities() {
  try {
    return new Set(JSON.parse(localStorage.getItem("read_activities") || "[]"));
  } catch {
    return new Set();
  }
}

/**
 * Marks a single activity as read by adding its key to the "read_activities"
 * set in localStorage.
 *
 * @param {string} key - Unique key identifying the activity (from {@link activityKey}).
 * @returns {void}
 */
function markActivityRead(key) {
  const read = getReadActivities();
  read.add(key);
  localStorage.setItem("read_activities", JSON.stringify([...read]));
}

/**
 * Generates a unique string key for an activity item by combining its type,
 * title, and timestamp.
 *
 * @param {{ type: string, title: string, timestamp: string }} a - Activity object.
 * @returns {string} Unique key for the activity.
 */
function activityKey(a) {
  return `${a.type}:${a.title}:${a.timestamp}`;
}

/**
 * Renders the list of recent activities into the activity feed element,
 * applying read/unread styling to each item.
 *
 * @param {Array<{ type: string, title: string, details: string, timestamp?: string }>} activities - Array of activity objects from the API.
 * @returns {void}
 */
function renderActivities(activities) {
  const list = document.getElementById("activity-list");
  if (!list) return;

  if (!activities.length) {
    list.innerHTML =
      '<div class="activity-empty">No recent activity yet. Start by submitting a paper!</div>';
    return;
  }

  const read = getReadActivities();

  list.innerHTML = activities
    .map((a) => {
      const timeStr = a.timestamp ? formatRelativeTime(a.timestamp) : "";
      const key = activityKey(a);
      const isRead = read.has(key);
      return `
      <div class="activity-item${isRead ? " activity-read" : " activity-unread"}" data-key="${escapeHtml(key)}">
        <div class="${getActivityDotClass(a.type)}"></div>
        <div class="activity-text">
          <div class="activity-title">${escapeHtml(a.title)}</div>
          <div class="activity-details">${escapeHtml(a.details)}</div>
        </div>
        <div class="activity-right">
          <span class="activity-time">${timeStr}</span>
          ${isRead ? "" : `<span class="activity-unread-dot"></span>`}
        </div>
      </div>
    `;
    })
    .join("");

  staggerItems(list, ".activity-item");
}

/**
 * Marks all currently visible activity items as read, updates their CSS
 * classes to reflect the read state, removes unread indicator dots, and
 * refreshes sidebar badge counts.
 *
 * @returns {void}
 */
function markAllActivitiesRead() {
  const list = document.getElementById("activity-list");
  if (!list) return;
  list.querySelectorAll(".activity-item[data-key]").forEach((item) => {
    markActivityRead(item.dataset.key);
    item.classList.remove("activity-unread");
    item.classList.add("activity-read");
    item.querySelector(".activity-unread-dot")?.remove();
  });
  updateSidebarBadges(allPapers);
}

// ── Sidebar badges ─────────────────────────────────────────────────────────

/**
 * Counts the number of activity items currently rendered in the feed that
 * have not yet been read by the user.
 *
 * @returns {number} Count of unread activity items.
 */
function countUnreadActivities() {
  const read = getReadActivities();
  const items = document.querySelectorAll(".activity-item[data-key]");
  let count = 0;
  items.forEach((item) => {
    if (!read.has(item.dataset.key)) count++;
  });
  return count;
}

/**
 * Calculates pending review request counts and unread activity counts, then
 * updates the numeric badges on the relevant sidebar navigation links.
 *
 * @param {Array<Object>} papers - Array of paper objects from the dashboard API.
 * @returns {void}
 */
function updateSidebarBadges(papers) {
  const list = papers || [];
  // Reviewer: pending assignment requests
  const pendingCount = list.filter(
    (p) => p.role === "reviewer" && p.assignment_status === "pending"
  ).length;
  // Author: papers with pending extension requests from their reviewers
  const extensionCount = list.filter(
    (p) => p.role === "author" && p.extension_requested && p.extension_approved === null
  ).length;

  setBadge('[data-section="papers"]', pendingCount + extensionCount);

  const unread = countUnreadActivities();
  setBadge('[data-section="overview"]', unread);
}

/**
 * Adds or removes a numeric badge on a sidebar link element. The badge is
 * appended as a child `<span>` and removed when the count drops to zero.
 *
 * @param {string} selector - CSS selector string identifying the sidebar link element.
 * @param {number} count - Badge value; 0 or below removes the badge.
 * @returns {void}
 */
function setBadge(selector, count) {
  const btn = document.querySelector(selector);
  if (!btn) return;
  let badge = btn.querySelector(".sidebar-badge");
  if (count > 0) {
    if (!badge) {
      badge = document.createElement("span");
      badge.className = "sidebar-badge";
      btn.appendChild(badge);
    }
    badge.textContent = count;
  } else if (badge) {
    badge.remove();
  }
}

// ── Papers section ─────────────────────────────────────────────────────────
const FINAL_STATUSES = new Set(["accepted", "rejected", "published"]);

/**
 * Returns true when the paper is authored by the current user and has been published.
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isPublishedPaper(p) {
  return p.role === "author" && p.status === "published";
}

/**
 * Returns true when the paper is authored by the current user and has been rejected.
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isRejectedPaper(p) {
  return p.role === "author" && p.status === "rejected";
}

/**
 * Returns true when all assigned reviewers have submitted their reviews and
 * the author has not yet made a final decision (publish or reject).
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isCompletePaper(p) {
  // All reviewers submitted reviews — author can evaluate them and mark Published/Rejected.
  return p.role === "author" && !!p.all_reviews_done && !FINAL_STATUSES.has(p.status);
}

/**
 * Returns true when the paper is still actively being authored (no final
 * status, no reviews done yet).
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isAuthorPaper(p) {
  return p.role === "author" && !FINAL_STATUSES.has(p.status) && !p.all_reviews_done;
}

/**
 * Returns true when the current user is a reviewer with a pending (not yet
 * accepted or declined) assignment on this paper.
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isPendingRequest(p) {
  return p.role === "reviewer" && p.assignment_status === "pending";
}

/**
 * Returns true when the current user has an active (accepted) review in
 * progress for this paper.
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isActiveReview(p) {
  return p.role === "reviewer" && p.assignment_status === "in_progress";
}

/**
 * Returns true when a paper does not fit any other specific category and
 * should appear in the catch-all "History" list.
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {boolean}
 */
function isHistoryPaper(p) {
  return (
    !isAuthorPaper(p) &&
    !isPendingRequest(p) &&
    !isActiveReview(p) &&
    !isCompletePaper(p) &&
    !isPublishedPaper(p) &&
    !isRejectedPaper(p)
  );
}

/**
 * Renders the full papers section by categorising papers into author,
 * pending-request, active-review, awaiting-decision, published, rejected,
 * and history lists, then injecting shared modals and wiring all button
 * interactions.
 *
 * @param {Array<Object>} papers - Array of paper objects from the dashboard API.
 * @param {string} memberType - The current user's membership type (e.g. "member", "guest").
 * @returns {void}
 */
function renderPapersTable(papers, memberType) {
  allPapers = papers || [];
  updateSidebarBadges(allPapers);
  const container = document.getElementById("papers-content");
  if (!container) return;

  const isGuest = (memberType || localStorage.getItem("active_lab_member_type")) === "guest";

  const authorPapers = allPapers.filter(isAuthorPaper);
  const pendingReqs = allPapers.filter(isPendingRequest);
  const activeReviews = allPapers.filter(isActiveReview);
  const waiting = allPapers.filter(isCompletePaper);
  const publishedList = allPapers.filter(isPublishedPaper);
  const rejectedList = allPapers.filter(isRejectedPaper);
  const history = allPapers.filter(isHistoryPaper);

  const empty = (msg) => `<div class="activity-empty">${msg}</div>`;

  const reviewerSections = isGuest
    ? ""
    : `
    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">Pending Review Requests</h3>
    </div>
    <div id="papers-pending-list" class="mp-list">${pendingReqs.length ? "" : empty("No pending review requests.")}</div>

    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">Active Reviews</h3>
    </div>
    <div id="papers-inprogress-list" class="mp-list">${activeReviews.length ? "" : empty("No active reviews.")}</div>

    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">Complete — Awaiting Decision</h3>
    </div>
    <div id="papers-waiting-list" class="mp-list">${waiting.length ? "" : empty("No papers awaiting decision.")}</div>
  `;

  container.innerHTML = `
    <div class="section-header" style="margin-bottom:0;"><h2>My Papers</h2></div>

    <div class="lm-subsection-header" style="margin-top:24px;">
      <h3 class="ld-subsection-title">Author Papers</h3>
    </div>
    <div id="papers-author-list" class="mp-list">${authorPapers.length ? "" : empty("No submitted papers.")}</div>

    ${reviewerSections}

    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">Published</h3>
    </div>
    <div id="papers-published-list" class="mp-list">${publishedList.length ? "" : empty("No published papers yet.")}</div>

    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">Rejected</h3>
    </div>
    <div id="papers-rejected-list" class="mp-list">${rejectedList.length ? "" : empty("No rejected papers.")}</div>

    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">History</h3>
    </div>
    <div id="papers-history-list" class="mp-list mp-list-scrollable">${history.length ? "" : empty("No past papers.")}</div>
  `;

  // Submit review confirmation modal (body-mounted)
  let submitModal = document.getElementById("mp-submit-modal");
  if (submitModal) submitModal.remove();
  submitModal = document.createElement("div");
  submitModal.id = "mp-submit-modal";
  submitModal.className = "lm-modal hidden";
  submitModal.innerHTML = `
    <div class="lm-modal-backdrop"></div>
    <div class="lm-modal-card" style="max-width:400px;text-align:left;">
      <button type="button" class="lm-modal-close" id="mp-submit-close">&times;</button>
      <h3 style="margin-bottom:12px;">Submit Review</h3>
      <p style="color:var(--text-secondary);font-size:.9rem;line-height:1.5;margin:0 0 20px;">Are you sure you want to submit this review? This action cannot be undone.</p>
      <div class="am-modal-error hidden" id="mp-submit-error"></div>
      <div style="display:flex;gap:10px;justify-content:flex-end;">
        <button type="button" class="btn btn-secondary" id="mp-submit-cancel">Cancel</button>
        <button type="button" class="btn btn-primary" id="mp-submit-confirm">Yes, Submit</button>
      </div>
    </div>
  `;
  document.body.appendChild(submitModal);

  // Decline reason modal (body-mounted)
  let declineModal = document.getElementById("mp-decline-modal");
  if (declineModal) declineModal.remove();
  declineModal = document.createElement("div");
  declineModal.id = "mp-decline-modal";
  declineModal.className = "lm-modal hidden";
  declineModal.innerHTML = `
    <div class="lm-modal-backdrop"></div>
    <div class="lm-modal-card" style="max-width:440px;text-align:left;">
      <button type="button" class="lm-modal-close" id="mp-decline-close">&times;</button>
      <h3 style="margin-bottom:8px;">Decline Review Request</h3>
      <p style="color:var(--text-secondary);font-size:.9rem;line-height:1.5;margin:0 0 16px;">Please let us know why you are declining this assignment.</p>
      <label class="am-label" style="display:block;margin-bottom:6px;">Reason</label>
      <textarea id="mp-decline-reason" class="ld-input" rows="4" placeholder="e.g. conflict of interest, time constraints..."></textarea>
      <div class="am-modal-error hidden" id="mp-decline-error" style="margin-top:10px;"></div>
      <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:18px;">
        <button type="button" class="btn btn-secondary" id="mp-decline-cancel">Cancel</button>
        <button type="button" class="btn btn-danger" id="mp-decline-confirm">Decline Assignment</button>
      </div>
    </div>
  `;
  document.body.appendChild(declineModal);

  // Extension request modal (body-mounted)
  let extModal = document.getElementById("mp-ext-modal");
  if (extModal) extModal.remove();
  extModal = document.createElement("div");
  extModal.id = "mp-ext-modal";
  extModal.className = "lm-modal hidden";
  extModal.innerHTML = `
    <div class="lm-modal-backdrop"></div>
    <div class="lm-modal-card" style="max-width:460px;text-align:left;">
      <button type="button" class="lm-modal-close" id="mp-ext-close">&times;</button>
      <h3 style="margin-bottom:8px;">Request Deadline Extension</h3>
      <p style="color:var(--text-secondary);font-size:.9rem;line-height:1.5;margin:0 0 18px;">Your request will be sent to the lab director. The review status won't change until the director approves it.</p>
      <label class="am-label" style="display:block;margin-bottom:6px;">Reason for extension</label>
      <textarea id="mp-ext-reason" class="ld-input" rows="3" placeholder="Explain why you need more time..."></textarea>
      <label class="am-label" style="display:block;margin:14px 0 6px;">Requested new deadline</label>
      <input type="date" id="mp-ext-date" class="ld-input" style="width:100%;" />
      <div class="am-modal-error hidden" id="mp-ext-error" style="margin-top:10px;"></div>
      <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:18px;">
        <button type="button" class="btn btn-secondary" id="mp-ext-cancel">Cancel</button>
        <button type="button" class="btn btn-primary" id="mp-ext-confirm">Send Request</button>
      </div>
    </div>
  `;
  document.body.appendChild(extModal);

  // Pending extension info popup (body-mounted)
  let extInfoModal = document.getElementById("mp-ext-info-modal");
  if (extInfoModal) extInfoModal.remove();
  extInfoModal = document.createElement("div");
  extInfoModal.id = "mp-ext-info-modal";
  extInfoModal.className = "lm-modal hidden";
  extInfoModal.innerHTML = `
    <div class="lm-modal-backdrop"></div>
    <div class="lm-modal-card" style="max-width:420px;text-align:left;">
      <button type="button" class="lm-modal-close" id="mp-ext-info-close">&times;</button>
      <h3 style="margin-bottom:12px;">Extension Already Requested</h3>
      <div id="mp-ext-info-body" style="margin-bottom:18px;"></div>
      <p style="color:var(--text-secondary);font-size:.85rem;margin:0 0 18px;">Would you like to modify this request?</p>
      <div style="display:flex;gap:10px;justify-content:flex-end;">
        <button type="button" class="btn btn-secondary" id="mp-ext-info-close2">Close</button>
        <button type="button" class="btn btn-primary" id="mp-ext-info-edit">Edit Request</button>
      </div>
    </div>
  `;
  document.body.appendChild(extInfoModal);

  // Evaluate reviewer modal (body-mounted, wide)
  let evalModal = document.getElementById("mp-eval-modal");
  if (evalModal) evalModal.remove();
  evalModal = document.createElement("div");
  evalModal.id = "mp-eval-modal";
  evalModal.className = "lm-modal hidden";
  evalModal.innerHTML = `
    <div class="lm-modal-backdrop"></div>
    <div class="mp-eval-card">
      <div class="mp-eval-header">
        <div>
          <h3 id="mp-eval-title">Evaluate Reviewer</h3>
          <p id="mp-eval-subtitle" class="lm-modal-desc" style="margin:4px 0 0;"></p>
        </div>
        <button type="button" class="lm-modal-close" id="mp-eval-close" style="position:static;font-size:1.8rem;">&times;</button>
      </div>
      <div id="mp-eval-questions" class="mp-eval-questions"></div>
      <div class="mp-eval-footer">
        <div class="am-modal-error hidden" id="mp-eval-error"></div>
        <div style="display:flex;gap:10px;justify-content:flex-end;">
          <button type="button" class="btn btn-secondary" id="mp-eval-cancel">Cancel</button>
          <button type="button" class="btn btn-primary" id="mp-eval-submit">Submit Evaluation</button>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(evalModal);

  renderPaperCards("papers-author-list", authorPapers, false);
  renderPaperCards("papers-pending-list", pendingReqs, false, { showAiReview: false });
  renderPaperCards("papers-inprogress-list", activeReviews, false, { showAiReview: false });
  renderPaperCards("papers-waiting-list", waiting, true, { showMarkDecision: true });
  renderPaperCards("papers-published-list", publishedList, false);
  renderPaperCards("papers-rejected-list", rejectedList, false, { showResubmit: true });
  renderPaperCards("papers-history-list", history, false);
  wireSubmitModal();
  wireDeclineModal();
  wireExtModal();
  wireEvalModal();
}

/**
 * Renders a list of paper cards into the specified container, wires the view,
 * AI-review, reviewer-action, evaluate, mark-decision, and resubmit buttons,
 * and resumes any active AI review jobs.
 *
 * @param {string} containerId - ID of the container element to render into.
 * @param {Array<Object>} papers - Papers to render as cards.
 * @param {boolean} showEvaluate - Whether to show the "Evaluate Reviewer" button.
 * @param {Object} [opts] - Optional rendering flags.
 * @param {boolean} [opts.showMarkDecision=false] - Show published/rejected decision buttons.
 * @param {boolean} [opts.showResubmit=false] - Show the resubmit button for rejected papers.
 * @param {boolean} [opts.showAiReview=true] - Show the AI review button when an Overleaf link exists.
 * @returns {void}
 */
function renderPaperCards(containerId, papers, showEvaluate, opts = {}) {
  if (!papers.length) return;
  const container = document.getElementById(containerId);
  if (!container) return;

  const { showMarkDecision = false, showResubmit = false, showAiReview = true } = opts;

  container.innerHTML = papers
    .map((p) => {
      const date = p.submitted_at || p.created_at;
      const dateStr = date ? new Date(date).toLocaleDateString() : "—";
      const overleafBtn = p.overleaf_link
        ? `<a href="${escapeHtml(p.overleaf_link)}" target="_blank" rel="noopener" class="btn btn-chip btn-chip-teal">Overleaf ↗</a>`
        : "";
      const aiReviewBtn = showAiReview && p.overleaf_link
        ? `<button id="ai-btn-${p.paper_id}" class="btn btn-chip btn-chip-ai mp-ai-review-btn"
             data-paper-id="${p.paper_id}" data-overleaf-url="${escapeHtml(p.overleaf_link)}"
             title="Run AI review and post inline comments to Overleaf">
             ✨ AI Review
           </button><span id="ai-badge-${p.paper_id}" style="display:none;"></span>`
        : "";
      const reviewerActions = buildReviewerActions(p);
      const evaluateBtn =
        showEvaluate && (p.unevaluated_review_count || 0) > 0
          ? `<button class="btn btn-chip btn-chip-purple mp-evaluate-btn" data-paper-id="${p.paper_id}" data-paper-title="${escapeHtml(p.title)}">Evaluate Reviewer</button>`
          : "";
      // Author must evaluate every reviewer before deciding the paper's outcome.
      const allEvaluated = (p.unevaluated_review_count || 0) === 0;
      const markBtns =
        showMarkDecision && allEvaluated
          ? `<button class="btn btn-chip btn-chip-green mp-mark-published" data-paper-id="${p.paper_id}">Mark as Published</button>
         <button class="btn btn-chip btn-chip-red mp-mark-rejected" data-paper-id="${p.paper_id}">Mark as Rejected</button>`
          : "";
      const resubmitBtn = showResubmit
        ? `<button class="btn btn-chip btn-chip-purple mp-resubmit-btn" data-paper-id="${p.paper_id}">Resubmit</button>`
        : "";
      const versionTag = p.version
        ? `<span class="mp-author" style="opacity:.85;">${escapeHtml(p.version)}</span>`
        : "";

      return `
      <div class="mp-card">
        <div class="mp-card-top">
          <div class="mp-card-info">
            <span class="mp-card-title" title="${escapeHtml(p.title)}">${escapeHtml(p.title)}</span>
            <div class="mp-card-meta">
              <span class="role-tag ${p.role}">${p.role}</span>
              <span class="mp-author">Author: ${escapeHtml(p.author_name || "—")}</span>
              ${versionTag}
              ${p.deadline ? deadlineBadge(p.deadline) : ""}
            </div>
          </div>
          <div class="mp-card-actions">
            ${overleafBtn}
            ${aiReviewBtn}
            <button class="btn btn-chip mp-view-btn" data-id="${p.paper_id}">View</button>
            ${reviewerActions}
            ${evaluateBtn}
            ${markBtns}
            ${resubmitBtn}
          </div>
        </div>
      </div>`;
    })
    .join("");

  staggerItems(container, ".mp-card");

  container.querySelectorAll(".mp-view-btn").forEach((btn) => {
    btn.addEventListener("click", () => showPaperDetails(btn.dataset.id));
  });

  // Wire AI Review buttons and resume any running jobs
  container.querySelectorAll(".mp-ai-review-btn").forEach((btn) => {
    const { paperId, overleafUrl } = btn.dataset;
    btn.addEventListener("click", () => _triggerAiReview(paperId, overleafUrl));
    _resumeCardJobIfActive(paperId);
  });

  wireReviewerButtons(container);
  wireEvaluateButtons(container);
  wireMarkDecisionButtons(container);
  wireResubmitButtons(container);
}

/**
 * Wires "Mark as Published" and "Mark as Rejected" buttons within a container.
 * Calls the status update API on click and re-renders the papers table on success.
 *
 * @param {Element} container - Container element holding the decision buttons.
 * @returns {void}
 */
function wireMarkDecisionButtons(container) {
  container.querySelectorAll(".mp-mark-published").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Mark this paper as Published?")) return;
      btn.disabled = true;
      try {
        await updatePaperStatus(btn.dataset.paperId, "published");
        const updated = await apiRequest("/dashboard");
        renderPapersTable(updated.papers, updated.member_type);
      } catch (err) {
        alert(err.message || "Failed to mark as published.");
        btn.disabled = false;
      }
    });
  });
  container.querySelectorAll(".mp-mark-rejected").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (
        !confirm("Mark this paper as Rejected? You will be able to resubmit to a different venue.")
      )
        return;
      btn.disabled = true;
      try {
        await updatePaperStatus(btn.dataset.paperId, "rejected");
        const updated = await apiRequest("/dashboard");
        renderPapersTable(updated.papers, updated.member_type);
      } catch (err) {
        alert(err.message || "Failed to mark as rejected.");
        btn.disabled = false;
      }
    });
  });
}

/**
 * Wires "Resubmit" buttons within a container. On click, navigates to the
 * submit-paper section and prefills the form with the rejected paper's data.
 *
 * @param {Element} container - Container element holding the resubmit buttons.
 * @returns {void}
 */
function wireResubmitButtons(container) {
  container.querySelectorAll(".mp-resubmit-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const paperId = btn.dataset.paperId;
      const paper = (allPapers || []).find((p) => String(p.paper_id) === String(paperId));
      if (!paper) return;
      // Switch to submit-paper section then prefill in resubmit mode
      navigateToSection("submit-paper");
      setTimeout(() => prefillForResubmit(paper), 50);
    });
  });
}

/**
 * Generates an HTML badge string indicating the review deadline. Urgent
 * styling (red with warning icon) is applied when the deadline is within
 * 3 days or has already passed.
 *
 * @param {string} deadline - ISO 8601 deadline string.
 * @returns {string} HTML string for the deadline badge, or empty string if no deadline.
 */
function deadlineBadge(deadline) {
  if (!deadline) return "";
  const ms = new Date(deadline) - Date.now();
  const days = Math.ceil(ms / 86400000);
  const label = new Date(deadline).toLocaleDateString();
  if (days <= 0) {
    return `<span class="mp-deadline mp-deadline-urgent">⚠ Due ${label}</span>`;
  }
  if (days <= 3) {
    return `<span class="mp-deadline mp-deadline-urgent">⚠ Due ${label} (${days}d left)</span>`;
  }
  return `<span class="mp-deadline">Due ${label}</span>`;
}

/**
 * Builds the HTML string for reviewer action buttons (accept, decline,
 * submit review, request extension) appropriate for the given paper's
 * current assignment status.
 *
 * @param {Object} p - Paper object from the dashboard API.
 * @returns {string} HTML string containing zero or more action buttons.
 */
function buildReviewerActions(p) {
  if (p.role !== "reviewer") return "";
  if (p.assignment_status === "pending") {
    const isForceAssigned = !!p.is_force_assigned;
    // Extension rejected = extension_approved is explicitly false and no active pending request
    const extensionRejected = p.extension_approved === false && !p.extension_requested;
    const declineBtn = isForceAssigned
      ? ""
      : `<button class="btn btn-chip btn-chip-red mp-decline-btn" data-aid="${p.assignment_id}">Decline</button>`;
    let extBtn = "";
    if (!extensionRejected) {
      const label = p.extension_requested ? "Edit Extension Request" : "Request Extension";
      extBtn = `<button class="btn btn-chip btn-chip-orange mp-ext-btn"
          data-aid="${p.assignment_id}"
          data-deadline="${p.deadline || ""}"
          data-pending="${p.extension_requested ? "1" : "0"}"
          data-ext-reason="${escapeHtml(p.extension_reason || "")}"
          data-ext-days="${p.extension_days || ""}">${label}</button>`;
    }
    return `<button class="btn btn-chip btn-chip-green mp-accept-btn" data-aid="${p.assignment_id}">Accept</button>${declineBtn}${extBtn}`;
  }
  if (p.assignment_status === "in_progress") {
    // Deadline is fixed after accepting — no extension button
    return `<button class="btn btn-chip btn-chip-purple mp-review-btn" data-aid="${p.assignment_id}">Submit Review</button>`;
  }
  return "";
}

/**
 * Wires accept, decline, submit-review, and extension-request buttons inside
 * a paper-list container to their respective modal triggers and API calls.
 *
 * @param {Element} container - Container element holding the reviewer action buttons.
 * @returns {void}
 */
function wireReviewerButtons(container) {
  container.querySelectorAll(".mp-accept-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await acceptAssignment(btn.dataset.aid);
        const updated = await apiRequest("/dashboard");
        renderPapersTable(updated.papers, updated.member_type);
      } catch (err) {
        alert(err.message || "Failed to accept assignment");
        btn.disabled = false;
      }
    });
  });

  container.querySelectorAll(".mp-decline-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const modal = document.getElementById("mp-decline-modal");
      if (modal) {
        modal.dataset.aid = btn.dataset.aid;
        modal.classList.remove("hidden");
      }
    });
  });

  container.querySelectorAll(".mp-review-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const modal = document.getElementById("mp-submit-modal");
      if (modal) {
        modal.dataset.aid = btn.dataset.aid;
        modal.classList.remove("hidden");
      }
    });
  });

  container.querySelectorAll(".mp-ext-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.pending === "1") {
        const infoModal = document.getElementById("mp-ext-info-modal");
        if (!infoModal) return;
        infoModal.dataset.aid = btn.dataset.aid;
        infoModal.dataset.deadline = btn.dataset.deadline || "";
        infoModal.dataset.reason = btn.dataset.extReason || "";
        infoModal.dataset.days = btn.dataset.extDays || "";

        const body = document.getElementById("mp-ext-info-body");
        if (body) {
          const dl = btn.dataset.deadline
            ? new Date(btn.dataset.deadline).toLocaleDateString()
            : "—";
          const days = btn.dataset.extDays ? `${btn.dataset.extDays} days` : "—";
          const reason = btn.dataset.extReason || "—";
          body.innerHTML = `
            <div class="ext-info-row"><span class="ext-info-label">Current deadline</span><span class="ext-info-val">${dl}</span></div>
            <div class="ext-info-row"><span class="ext-info-label">Requested extra</span><span class="ext-info-val">${days}</span></div>
            <div class="ext-info-row"><span class="ext-info-label">Reason</span><span class="ext-info-val" style="white-space:pre-wrap;">${escapeHtml(reason)}</span></div>
          `;
        }
        infoModal.classList.remove("hidden");

        document
          .getElementById("mp-ext-info-close")
          ?.addEventListener("click", () => infoModal.classList.add("hidden"), { once: true });
        document
          .getElementById("mp-ext-info-close2")
          ?.addEventListener("click", () => infoModal.classList.add("hidden"), { once: true });
        infoModal
          .querySelector(".lm-modal-backdrop")
          ?.addEventListener("click", () => infoModal.classList.add("hidden"), { once: true });

        document.getElementById("mp-ext-info-edit")?.addEventListener(
          "click",
          () => {
            infoModal.classList.add("hidden");
            openExtModal(btn);
          },
          { once: true }
        );
        return;
      }
      openExtModal(btn);
    });
  });
}

/**
 * Opens the extension-request modal and pre-fills it with data from the
 * originating button's data attributes (existing reason, current deadline,
 * previously requested days).
 *
 * @param {HTMLButtonElement} btn - The extension-request button that was clicked.
 * @returns {void}
 */
function openExtModal(btn) {
  const modal = document.getElementById("mp-ext-modal");
  if (!modal) return;
  modal.dataset.aid = btn.dataset.aid;
  modal.dataset.deadline = btn.dataset.deadline || "";
  const dateInput = document.getElementById("mp-ext-date");
  const reasonTA = document.getElementById("mp-ext-reason");
  if (reasonTA) reasonTA.value = btn.dataset.extReason || "";
  if (dateInput) {
    if (btn.dataset.deadline) {
      const currentDl = new Date(btn.dataset.deadline);
      const minDate = new Date(currentDl);
      minDate.setDate(minDate.getDate() + 1);
      dateInput.min = minDate.toISOString().split("T")[0];
    } else {
      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      dateInput.min = tomorrow.toISOString().split("T")[0];
    }
    // Pre-fill date if days known
    if (btn.dataset.extDays && btn.dataset.deadline) {
      const base = new Date(btn.dataset.deadline);
      base.setDate(base.getDate() + parseInt(btn.dataset.extDays));
      dateInput.value = base.toISOString().split("T")[0];
    } else {
      dateInput.value = "";
    }
  }
  modal.classList.remove("hidden");
}

/**
 * Wires the decline-assignment modal's close, cancel, and confirm buttons.
 * On confirm, calls the decline API with the provided reason and refreshes
 * the papers table.
 *
 * @returns {void}
 */
function wireDeclineModal() {
  const modal = document.getElementById("mp-decline-modal");
  if (!modal) return;

  const close = () => {
    modal.classList.add("hidden");
    const ta = document.getElementById("mp-decline-reason");
    if (ta) ta.value = "";
    document.getElementById("mp-decline-error")?.classList.add("hidden");
  };

  modal.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);
  document.getElementById("mp-decline-close")?.addEventListener("click", close);
  document.getElementById("mp-decline-cancel")?.addEventListener("click", close);

  document.getElementById("mp-decline-confirm")?.addEventListener("click", async () => {
    const reason = document.getElementById("mp-decline-reason")?.value?.trim() || "";
    const errEl = document.getElementById("mp-decline-error");
    const confirmBtn = document.getElementById("mp-decline-confirm");
    if (!reason) {
      if (errEl) {
        errEl.textContent = "Please enter a reason for declining.";
        errEl.classList.remove("hidden");
      }
      return;
    }
    confirmBtn.disabled = true;
    errEl?.classList.add("hidden");
    try {
      await declineAssignment(modal.dataset.aid, { reason });
      close();
      const updated = await apiRequest("/dashboard");
      renderPapersTable(updated.papers, updated.member_type);
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || "Failed to decline.";
        errEl.classList.remove("hidden");
      }
      confirmBtn.disabled = false;
    }
  });
}

/**
 * Wires the deadline-extension request modal's close, cancel, and confirm
 * buttons. Validates that a reason and a future date are provided, calculates
 * the number of extra days, calls the extension API, and refreshes the papers
 * table on success.
 *
 * @returns {void}
 */
function wireExtModal() {
  const modal = document.getElementById("mp-ext-modal");
  if (!modal) return;

  const close = () => {
    modal.classList.add("hidden");
    const ta = document.getElementById("mp-ext-reason");
    if (ta) ta.value = "";
    document.getElementById("mp-ext-error")?.classList.add("hidden");
  };

  modal.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);
  document.getElementById("mp-ext-close")?.addEventListener("click", close);
  document.getElementById("mp-ext-cancel")?.addEventListener("click", close);

  document.getElementById("mp-ext-confirm")?.addEventListener("click", async () => {
    const reason = document.getElementById("mp-ext-reason")?.value?.trim();
    const dateVal = document.getElementById("mp-ext-date")?.value;
    const errEl = document.getElementById("mp-ext-error");
    const confirmBtn = document.getElementById("mp-ext-confirm");

    if (!reason) {
      if (errEl) {
        errEl.textContent = "Please enter a reason.";
        errEl.classList.remove("hidden");
      }
      return;
    }
    if (!dateVal) {
      if (errEl) {
        errEl.textContent = "Please select a new deadline date.";
        errEl.classList.remove("hidden");
      }
      return;
    }

    // Normalize both to local midnight to avoid timezone off-by-one
    const [ey, em, ed] = dateVal.split("-").map(Number);
    const newDateLocal = new Date(ey, em - 1, ed);
    const baseDeadline = modal.dataset.deadline ? new Date(modal.dataset.deadline) : new Date();
    const baseLocal = new Date(
      baseDeadline.getFullYear(),
      baseDeadline.getMonth(),
      baseDeadline.getDate()
    );
    const days = Math.round((newDateLocal - baseLocal) / 86400000);
    if (days < 1) {
      if (errEl) {
        errEl.textContent = "Please select a future date.";
        errEl.classList.remove("hidden");
      }
      return;
    }

    confirmBtn.disabled = true;
    errEl?.classList.add("hidden");
    try {
      await requestExtension(modal.dataset.aid, { reason, days });
      close();
      const updated = await apiRequest("/dashboard");
      renderPapersTable(updated.papers, updated.member_type);
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || "Failed to send request.";
        errEl.classList.remove("hidden");
      }
      confirmBtn.disabled = false;
    }
  });
}

/**
 * Wires "Evaluate Reviewer" buttons within a container to open the evaluation
 * modal for the corresponding paper.
 *
 * @param {Element} container - Container element holding the evaluate buttons.
 * @returns {void}
 */
function wireEvaluateButtons(container) {
  container.querySelectorAll(".mp-evaluate-btn").forEach((btn) => {
    btn.addEventListener("click", () => openEvalModal(btn.dataset.paperId, btn.dataset.paperTitle));
  });
}

let evalQuestions = [];

/**
 * Opens the reviewer-evaluation modal for a given paper. Fetches evaluation
 * questions and the list of unevaluated reviewers, then renders a star-rating
 * form for each question and optionally a reviewer picker if multiple
 * reviewers are pending.
 *
 * @param {string} paperId - UUID of the paper whose reviewers should be evaluated.
 * @param {string} paperTitle - Display title shown in the modal subtitle.
 * @returns {Promise<void>}
 */
async function openEvalModal(paperId, paperTitle) {
  const modal = document.getElementById("mp-eval-modal");
  if (!modal) return;

  document.getElementById("mp-eval-title").textContent = "Evaluate Reviewer";
  document.getElementById("mp-eval-subtitle").textContent = paperTitle;
  document.getElementById("mp-eval-error")?.classList.add("hidden");

  const qContainer = document.getElementById("mp-eval-questions");
  qContainer.innerHTML = '<div class="mr-loading">Loading...</div>';
  modal.classList.remove("hidden");

  try {
    evalQuestions = await getEvaluationQuestions();
    const reviewers = await getReviewersToEvaluate(paperId);

    if (!reviewers.length) {
      qContainer.innerHTML = '<div class="activity-empty">No reviewers to evaluate yet.</div>';
      return;
    }

    const pending = reviewers.filter((r) => !r.already_evaluated);
    if (!pending.length) {
      qContainer.innerHTML = '<div class="activity-empty">All reviewers have been evaluated.</div>';
      return;
    }

    modal.dataset.paperId = paperId;
    modal.dataset.reviewerId = pending[0].reviewer_id;

    const questionsHtml = `
      <div class="mp-eval-grid">${evalQuestions
        .map(
          (q, i) => `
        <div class="mp-eval-q-card">
          <p class="mp-eval-q-text">${i + 1}. ${escapeHtml(q.question_text)}</p>
          <div class="er-stars mp-eval-stars" data-index="${i}" data-max="${q.max_score}">
            ${Array.from(
              { length: q.max_score },
              (_, s) =>
                `<button type="button" class="er-star" data-value="${s + 1}">&#9733;</button>`
            ).join("")}
          </div>
        </div>`
        )
        .join("")}
      </div>
      <div class="mp-eval-comment-wrap">
        <label class="am-label">Comments (optional)</label>
        <textarea id="mp-eval-comment" class="ld-input" rows="4" placeholder="Any additional feedback about this reviewer..."></textarea>
      </div>`;

    const reviewerPickerHtml =
      pending.length > 1
        ? `<div style="margin-bottom:16px;">
           <label class="am-label" style="display:block;margin-bottom:6px;">Select Reviewer to Evaluate</label>
           <select id="mp-eval-reviewer-select" class="ld-input" style="width:100%;">
             ${pending.map((r) => `<option value="${r.reviewer_id}">${escapeHtml(r.reviewer_name)}</option>`).join("")}
           </select>
         </div>`
        : `<div style="margin-bottom:16px;padding:10px 14px;background:var(--bg-input);border:1px solid var(--border-input);border-radius:8px;font-size:.9rem;color:var(--text-secondary);">
           Evaluating: <strong style="color:var(--text-primary);">${escapeHtml(pending[0].reviewer_name)}</strong>
         </div>`;

    qContainer.innerHTML = reviewerPickerHtml + questionsHtml;

    const selectEl = document.getElementById("mp-eval-reviewer-select");
    if (selectEl) {
      selectEl.addEventListener("change", () => {
        modal.dataset.reviewerId = selectEl.value;
      });
    }

    qContainer.querySelectorAll(".mp-eval-stars").forEach((stars) => {
      stars.querySelectorAll(".er-star").forEach((btn) => {
        btn.addEventListener("mouseenter", () => hlStars(stars, +btn.dataset.value));
        btn.addEventListener("mouseleave", () => hlStars(stars, +stars.dataset.selected || 0));
        btn.addEventListener("click", () => {
          stars.dataset.selected = btn.dataset.value;
          hlStars(stars, +btn.dataset.value);
        });
      });
    });
  } catch (err) {
    qContainer.innerHTML = `<div class="activity-empty">${escapeHtml(err.message || "Failed to load.")}</div>`;
  }
}

/**
 * Highlights star buttons up to and including the specified value by toggling
 * the "active" class on each star in a star-rating group.
 *
 * @param {Element} starsEl - The star-group container element.
 * @param {number} upTo - The star value up to which buttons should be highlighted.
 * @returns {void}
 */
function hlStars(starsEl, upTo) {
  starsEl
    .querySelectorAll(".er-star")
    .forEach((b) => b.classList.toggle("active", +b.dataset.value <= upTo));
}

/**
 * Wires the reviewer-evaluation modal's close, cancel, and submit buttons.
 * On submit, validates that all questions have been rated, calls the
 * evaluation API, and refreshes the papers table on success.
 *
 * @returns {void}
 */
function wireEvalModal() {
  const modal = document.getElementById("mp-eval-modal");
  const close = () => modal?.classList.add("hidden");
  document.getElementById("mp-eval-close")?.addEventListener("click", close);
  document.getElementById("mp-eval-cancel")?.addEventListener("click", close);
  modal?.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);

  document.getElementById("mp-eval-submit")?.addEventListener("click", async () => {
    const paperId = modal.dataset.paperId;
    const reviewerId = modal.dataset.reviewerId;
    const errorEl = document.getElementById("mp-eval-error");
    const submitBtn = document.getElementById("mp-eval-submit");

    const starGroups = document.querySelectorAll(".mp-eval-stars");
    const scores = [];
    let missing = false;

    starGroups.forEach((g) => {
      const val = +g.dataset.selected || 0;
      if (!val) missing = true;
      scores.push(val);
    });

    if (missing) {
      errorEl.textContent = "Please rate all questions before submitting.";
      errorEl.classList.remove("hidden");
      return;
    }

    const comments = document.getElementById("mp-eval-comment")?.value?.trim() || null;

    submitBtn.disabled = true;
    errorEl.classList.add("hidden");
    try {
      await submitEvaluation(paperId, { reviewer_id: reviewerId, scores, comments });
      close();
      const updated = await apiRequest("/dashboard");
      renderPapersTable(updated.papers, updated.member_type);
    } catch (err) {
      errorEl.textContent = err.message || "Failed to submit evaluation.";
      errorEl.classList.remove("hidden");
    } finally {
      submitBtn.disabled = false;
    }
  });
}

/**
 * Wires the submit-review confirmation modal's close, cancel, and confirm
 * buttons. On confirm, submits the review via the API and refreshes the
 * papers table on success.
 *
 * @returns {void}
 */
function wireSubmitModal() {
  const modal = document.getElementById("mp-submit-modal");
  const close = () => modal?.classList.add("hidden");
  document.getElementById("mp-submit-close")?.addEventListener("click", close);
  document.getElementById("mp-submit-cancel")?.addEventListener("click", close);
  modal?.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);

  document.getElementById("mp-submit-confirm")?.addEventListener("click", async () => {
    const aid = modal.dataset.aid;
    const errorEl = document.getElementById("mp-submit-error");
    const confirmBtn = document.getElementById("mp-submit-confirm");

    confirmBtn.disabled = true;
    errorEl?.classList.add("hidden");
    try {
      await submitReview(aid, { score: 3, recommendation: "borderline" });
      close();
      const updated = await apiRequest("/dashboard");
      renderPapersTable(updated.papers, updated.member_type);
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err.message || "Failed to submit.";
        errorEl.classList.remove("hidden");
      }
    } finally {
      confirmBtn.disabled = false;
    }
  });
}

// ── Helpers ─────────────────────────────────────────────────────────────────
// ── Games hub ──────────────────────────────────────────────────────────────
// Tracks which user_id the games were last initialised for. When the active
// user changes (logout → login as someone else in the same tab), we force a
// re-init so the previous user's grid / state isn't shown.
let gamesInitialisedFor = { quiz: null, wordle: null };

/**
 * Initialises the games hub section. Resets game state to prevent stale DOM
 * from a previous user's session, restores the default tab (quiz), re-wires
 * the tab switcher buttons with fresh listeners, and lazily initialises the
 * default game.
 *
 * @returns {void}
 */
function initGamesHub() {
  // Always reset on entry: clears stale DOM from a previous user's session
  // that would otherwise stay visible after a same-page login switch.
  gamesInitialisedFor = { quiz: null, wordle: null };

  // Reset panels — show only quiz (default), hide everything else
  document.querySelectorAll(".game-panel").forEach((p) => p.classList.add("hidden"));
  document.getElementById("game-panel-quiz")?.classList.remove("hidden");

  // Wire tab switcher (clone removes any stale listeners from prior sessions)
  document.querySelectorAll(".game-tab").forEach((tab) => {
    const clone = tab.cloneNode(true);
    tab.parentNode.replaceChild(clone, tab);
    // Sync active class with the panel reset above
    clone.classList.toggle("active", clone.dataset.gameTab === "quiz");
    clone.addEventListener("click", () => {
      document.querySelectorAll(".game-tab").forEach((t) => t.classList.remove("active"));
      clone.classList.add("active");
      const name = clone.dataset.gameTab;
      document.querySelectorAll(".game-panel").forEach((p) => p.classList.add("hidden"));
      document.getElementById(`game-panel-${name}`)?.classList.remove("hidden");
      lazyInitGame(name);
    });
  });

  // Init the default tab (quiz)
  lazyInitGame("quiz");
}

/**
 * Lazily initialises a game tab the first time it is opened for the current
 * user. Skips re-initialisation if the game was already set up for the same
 * user ID in this session.
 *
 * @param {"quiz"|"wordle"} name - Identifier of the game tab to initialise.
 * @returns {void}
 */
function lazyInitGame(name) {
  const currentUser = localStorage.getItem("r2r_user_id") || "anon";
  if (name === "quiz" && gamesInitialisedFor.quiz !== currentUser) {
    gamesInitialisedFor.quiz = currentUser;
    initQuiz();
  }
  if (name === "wordle" && gamesInitialisedFor.wordle !== currentUser) {
    gamesInitialisedFor.wordle = currentUser;
    initWordle();
  }
}

/**
 * Sets the text content of a DOM element identified by its ID.
 *
 * @param {string} id - The DOM element ID.
 * @param {string|number} text - The text content to set.
 * @returns {void}
 */
function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

/**
 * Safely escapes a string for HTML insertion by delegating to the browser's
 * text-node serialization.
 *
 * @param {string} str - The raw string to escape.
 * @returns {string} HTML-escaped string.
 */
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str || "";
  return div.innerHTML;
}

/**
 * Formats an ISO 8601 timestamp as a human-readable relative time string
 * (e.g. "Just now", "5m ago", "2h ago", "3d ago") or falls back to a
 * localised date string for timestamps older than one week.
 *
 * @param {string} iso - ISO 8601 timestamp string.
 * @returns {string} Human-readable relative time string.
 */
function formatRelativeTime(iso) {
  const date = new Date(iso);
  const now = new Date();
  const diff = Math.floor((now - date) / 1000);
  if (diff < 60) return "Just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 604800) return `${Math.floor(diff / 86400)}d ago`;
  return date.toLocaleDateString();
}
