// ---------------------------------------------------------------------------
// dashboard.js — Full dashboard controller
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { clearToken } from "../services/auth.js";
import { toggleTheme, currentTheme } from "../components/theme.js";
import { getCurrentUser } from "../services/lab-api.js";
import { mountLabSwitcher } from "../components/lab-switcher.js";
import { initJoinLab } from "./join-lab.js";
import { showPaperSubmission } from "./paper-submission.js";
import { showAuthorVenues } from "./author-venue.js";
import { showMyReviews } from "./my-reviews.js";
import { showPaperDetails } from "./paper-details.js";
import { initQuiz } from "./game.js";
import { initWordle } from "./wordle.js";

let cachedData = null;
let allPapers = [];

// ── Public entry point ─────────────────────────────────────────────────────
export async function showDashboard(onLogout, onSwitchLab) {
  let user;
  try {
    user = await getCurrentUser();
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
  showRoleSidebar(user);
  initSidebarNav();
  initSidebarToggle();
  initDashThemeToggle();
  wireLogout(onLogout);
  wireDashSwitchLab(onSwitchLab);
  initJoinLab(user);

  // Load dashboard data from API
  try {
    cachedData = await apiRequest("/dashboard");
    renderOverview(cachedData, user);
    renderPapersTable(cachedData.papers);
    renderReviewsList(cachedData.papers);
  } catch {
    // API may not have data yet — render empty state
    renderOverview(null, user);
  }
}

// ── User info ──────────────────────────────────────────────────────────────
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
  setText("dash-lab-name", labName || "Bilsen");
}

function populateDashTopbarLab() {
  const labName = localStorage.getItem("active_lab_name") || "Lab";
  const isDir = localStorage.getItem("active_lab_is_director") === "1";
  const role = isDir ? "Lab Coordinator" : "Author";
  setText("dash-topbar-lab", labName);
  setText("dash-topbar-role", role);
}

function wireDashSwitchLab(onSwitchLab) {
  mountLabSwitcher("dash-switch-lab-btn", {
    onLabSelected: () => { if (onSwitchLab) onSwitchLab(); },
  });
}

// ── Role-based sidebar items ───────────────────────────────────────────────
function showRoleSidebar(user) {
  document.querySelectorAll("[class*='sidebar-role-']").forEach((el) => el.classList.add("hidden"));

  const isDirector = localStorage.getItem("active_lab_is_director") === "1";
  if (isDirector) {
    document.querySelectorAll(".sidebar-role-lab_director").forEach((el) => el.classList.remove("hidden"));
  }
  if (user.is_system_admin) {
    document.querySelectorAll(".sidebar-role-system_admin").forEach((el) => el.classList.remove("hidden"));
  }
}

// ── Sidebar navigation ─────────────────────────────────────────────────────
function initSidebarNav() {
  const links = document.querySelectorAll(".sidebar-link[data-section]");
  links.forEach((link) => {
    const clone = link.cloneNode(true);
    link.parentNode.replaceChild(clone, link);
    clone.addEventListener("click", () => {
      const section = clone.dataset.section;
      // Update active state
      document.querySelectorAll(".sidebar-link[data-section]").forEach((l) => l.classList.remove("active"));
      clone.classList.add("active");
      // Show matching section, hide others
      document.querySelectorAll(".dash-section").forEach((s) => s.classList.add("hidden"));
      const target = document.getElementById(`section-${section}`);
      if (target) {
        target.classList.remove("hidden");
        target.style.animation = "none";
        // eslint-disable-next-line no-void
        void target.offsetHeight;
        target.style.animation = "";
      }
      // Update topbar title
      setText("topbar-title", clone.querySelector("span")?.textContent || "Overview");

      if (section === "submit-paper") {
        showPaperSubmission();
      }
      if (section === "venues") {
        showAuthorVenues();
      }

      if (section === "my-reviews") {
        showMyReviews();
      }

      if (section === "game") {
        initGamesHub();
      }

      // Close sidebar on mobile
      document.getElementById("dash-sidebar")?.classList.remove("open");
    });
  });
}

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

function initDashThemeToggle() {
  const btn = document.getElementById("sidebar-theme-toggle");
  if (!btn) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);

  function syncIcons() {
    const isDark = currentTheme() === "dark";
    document.getElementById("dash-icon-sun")?.classList.toggle("hidden", isDark);
    document.getElementById("dash-icon-moon")?.classList.toggle("hidden", !isDark);
  }
  syncIcons();

  clone.addEventListener("click", () => {
    toggleTheme();
    syncIcons();
  });
}

// ── Logout ─────────────────────────────────────────────────────────────────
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
function renderOverview(data, user) {
  const stats = data?.stats || {};
  const badge = data?.badge || { name: "Newcomer", level: 1, icon: "🔰", color: "#94a3b8", progress: 0 };

  // Badge
  setText("badge-icon", badge.icon);
  setText("badge-name", badge.name);
  setText("badge-level", `Level ${badge.level}`);
  const progressBar = document.getElementById("badge-progress");
  if (progressBar) progressBar.style.width = `${badge.progress}%`;
  setText("badge-next", badge.next_level_name ? `Next: ${badge.next_level_name}` : "Max level reached!");

  // Stat cards
  const statGrid = document.getElementById("stat-grid");
  if (statGrid) {
    const cards = [
      { label: "Papers Authored", value: stats.total_papers_authored ?? 0, icon: "📄" },
      { label: "Reviews Completed", value: stats.total_reviews_completed ?? 0, icon: "✅" },
      { label: "Avg Review Score", value: stats.avg_review_score?.toFixed(1) ?? "0.0", icon: "⭐" },
      { label: "Reviewer Points", value: stats.reviewer_points?.toFixed(0) ?? "0", icon: "🏅" },
      { label: "Pending Reviews", value: stats.pending_assignments ?? 0, icon: "⏳" },
      { label: "Accepted Papers", value: stats.accepted_papers ?? 0, icon: "🎉" },
    ];
    statGrid.innerHTML = cards.map((c) => `
      <div class="stat-card">
        <span class="stat-icon">${c.icon}</span>
        <span class="stat-label">${c.label}</span>
        <span class="stat-value">${c.value}</span>
      </div>
    `).join("");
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
      ].map((c) => `
        <div class="stat-card">
          <span class="stat-icon">${c.icon}</span>
          <span class="stat-label">${c.label}</span>
          <span class="stat-value">${c.value}</span>
        </div>
      `).join("");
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
      ].map((c) => `
        <div class="stat-card">
          <span class="stat-icon">${c.icon}</span>
          <span class="stat-label">${c.label}</span>
          <span class="stat-value">${c.value}</span>
        </div>
      `).join("");
    }
  }

  // Recent activities
  renderActivities(data?.recent_activities || []);
}

function renderActivities(activities) {
  const list = document.getElementById("activity-list");
  if (!list) return;

  if (!activities.length) {
    list.innerHTML = '<div class="activity-empty">No recent activity yet. Start by submitting a paper!</div>';
    return;
  }

  list.innerHTML = activities.map((a) => {
    const timeStr = a.timestamp ? formatRelativeTime(a.timestamp) : "";
    return `
      <div class="activity-item">
        <div class="activity-dot ${a.type}"></div>
        <div class="activity-text">
          <div class="activity-title">${escapeHtml(a.title)}</div>
          <div class="activity-details">${escapeHtml(a.details)}</div>
        </div>
        <span class="activity-time">${timeStr}</span>
      </div>
    `;
  }).join("");
}

// ── Papers table ───────────────────────────────────────────────────────────
function renderPapersTable(papers) {
  allPapers = papers || [];
  const tbody = document.getElementById("papers-tbody");
  const empty = document.getElementById("papers-empty");
  if (!tbody) return;

  function render(filtered) {
    if (!filtered.length) {
      tbody.innerHTML = "";
      empty?.classList.remove("hidden");
      return;
    }
    empty?.classList.add("hidden");
    tbody.innerHTML = filtered.map((p) => `
      <tr>
        <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(p.title)}">${escapeHtml(p.title)}</td>
        <td><span class="role-tag ${p.role}">${p.role}</span></td>
        <td><span class="status-badge ${p.status.replace(/ /g, '_')}">${p.status.replace(/_/g, " ")}</span></td>
        <td>${p.version || "—"}</td>
        <td>${p.score != null ? `${p.score}/5` : "—"}</td>
        <td>${p.created_at ? new Date(p.created_at).toLocaleDateString() : "—"}</td>
        <td><button class="btn btn-ghost btn-sm btn-view-paper" data-id="${p.paper_id}">View</button></td>
      </tr>
    `).join("");

    // Attach listeners
    tbody.querySelectorAll(".btn-view-paper").forEach(btn => {
      btn.addEventListener("click", () => {
        showPaperDetails(btn.dataset.id);
      });
    });
  }

  render(allPapers);

  // Wire filters
  const roleFilter = document.getElementById("paper-filter-role");
  const statusFilter = document.getElementById("paper-filter-status");

  [roleFilter, statusFilter].forEach((sel) => {
    if (!sel) return;
    const clone = sel.cloneNode(true);
    sel.parentNode.replaceChild(clone, sel);
    clone.addEventListener("change", () => applyFilters());
  });

  function applyFilters() {
    const r = document.getElementById("paper-filter-role")?.value || "all";
    const s = document.getElementById("paper-filter-status")?.value || "all";
    let filtered = allPapers;
    if (r !== "all") filtered = filtered.filter((p) => p.role === r);
    if (s !== "all") filtered = filtered.filter((p) => p.status === s);
    render(filtered);
  }
}

// ── Reviews list ───────────────────────────────────────────────────────────
function renderReviewsList(papers) {
  const list = document.getElementById("reviews-list");
  if (!list) return;

  const reviewPapers = (papers || []).filter((p) => p.role === "reviewer");
  if (!reviewPapers.length) {
    list.innerHTML = '<div class="activity-empty">No review assignments yet.</div>';
    return;
  }

  list.innerHTML = reviewPapers.map((p) => `
    <div class="review-card">
      <div class="review-card-header">
        <span class="review-card-title">${escapeHtml(p.title)}</span>
        <span class="status-badge ${p.status.replace(/ /g, '_')}">${p.status.replace(/_/g, " ")}</span>
      </div>
      <div class="review-card-meta" style="display:flex; justify-content:space-between; align-items:center;">
        <span>Score: ${p.score != null ? `${p.score}/5` : "Pending"} · Version ${p.version || "—"} · ${p.created_at ? new Date(p.created_at).toLocaleDateString() : "—"}</span>
        <button class="btn btn-ghost btn-sm btn-view-review" data-id="${p.paper_id}">View Paper</button>
      </div>
    </div>
  `).join("");

  list.querySelectorAll(".btn-view-review").forEach((btn) => {
    btn.addEventListener("click", () => {
      showPaperDetails(btn.dataset.id);
    });
  });
}

// ── Helpers ─────────────────────────────────────────────────────────────────
// ── Games hub ──────────────────────────────────────────────────────────────
let gamesInitialised = { quiz: false, wordle: false };

function initGamesHub() {
  // Wire tab switcher (only once)
  document.querySelectorAll(".game-tab").forEach((tab) => {
    const clone = tab.cloneNode(true);
    tab.parentNode.replaceChild(clone, tab);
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

function lazyInitGame(name) {
  if (name === "quiz" && !gamesInitialised.quiz) {
    gamesInitialised.quiz = true;
    initQuiz();
  }
  if (name === "wordle" && !gamesInitialised.wordle) {
    gamesInitialised.wordle = true;
    initWordle();
  }
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str || "";
  return div.innerHTML;
}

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
