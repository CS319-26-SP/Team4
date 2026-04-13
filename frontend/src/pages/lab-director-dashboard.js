// ---------------------------------------------------------------------------
// lab-director-dashboard.js — Lab Director (Coordinator) dashboard controller
//
// This dashboard is rendered when the user signs in with "Lab Coordinator"
// selected on the login form. It currently runs on mock/empty-state data;
// swap `loadLabDirectorData()` out for a real API call once the backend
// endpoint is available.
// ---------------------------------------------------------------------------
import { clearToken } from "../services/auth.js";
import { toggleTheme, currentTheme } from "../components/theme.js";

const LAB_NAME_MAP = {
  bilsen: "BILSEN Lab",
  cs_ai: "AI Lab",
  cs_systems: "Systems Lab",
  cs_theory: "Theory Lab",
  ee_signals: "Signals Lab",
  ee_comm: "Communications Lab",
  me_robotics: "Robotics Lab",
};

// Placeholder shape used until the backend endpoint is live.
const EMPTY_DATA = {
  user: { name: "Lab Director", email: "" },
  lab: { name: "Your Lab" },
  kpi: [
    { label: "Lab Members", value: "—", sub: "Active researchers" },
    { label: "Papers in Review", value: "—", sub: "Currently under review" },
    { label: "Pending Assignments", value: "—", sub: "Awaiting reviewer" },
    { label: "Avg Review Score", value: "—", sub: "Out of 5" },
    { label: "Acceptance Rate", value: "—", sub: "Last 30 days" },
    { label: "On-time Reviews", value: "—", sub: "Submitted by deadline" },
  ],
  members: [],
  pendingAssignments: [],
  activeReviews: [],
  papers: [],
  activities: [],
  threads: [],
};

let currentData = null;

// ── Public entry point ─────────────────────────────────────────────────────
export async function showLabDirectorDashboard(onLogout) {
  // Hide every other top-level page, show this one
  document.getElementById("welcome-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");
  document.getElementById("dashboard-page")?.classList.add("hidden");
  document.getElementById("lab-director-page")?.classList.remove("hidden");

  currentData = await loadLabDirectorData();

  populateHeader(currentData);
  renderKPI(currentData.kpi);
  renderOverviewPreviews(currentData);
  renderMembers(currentData.members);
  renderPendingAssignments(currentData.pendingAssignments);
  renderActiveReviews(currentData.activeReviews);
  renderLabPapers(currentData.papers);
  renderActivity(currentData.activities);
  renderMessages(currentData.threads);
  wireSettingsForms(currentData.user, currentData.lab);

  initSidebarNav();
  initSidebarToggle();
  initThemeToggle();
  initProfileButton();
  wireLogout(onLogout);
}

function initProfileButton() {
  const btn = document.getElementById("ld-profile-btn");
  if (!btn) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);
  clone.addEventListener("click", () => {
    // Clear sidebar active state (profile isn't a sidebar item)
    document
      .querySelectorAll("#lab-director-page .sidebar-link[data-ld-section]")
      .forEach((l) => l.classList.remove("active"));
    document
      .querySelectorAll("#lab-director-page .dash-section")
      .forEach((s) => s.classList.add("hidden"));
    document.getElementById("ld-section-profile")?.classList.remove("hidden");
    setText("ld-topbar-title", "Your Profile");
    document.getElementById("ld-sidebar")?.classList.remove("open");
  });
}

// ── Data loader (swap for real API when backend is ready) ─────────────────
async function loadLabDirectorData() {
  // TODO(backend-integration): replace with a real request.
  //
  // Example once the backend lab-director endpoint exists:
  //   const data = await apiRequest("/lab-director/dashboard");
  //   return normalizeLabDirectorPayload(data);
  //
  // Until then, we render an empty-state version of the page so the layout,
  // routing, theming, and navigation can all be reviewed end-to-end.
  const lab = localStorage.getItem("selected_lab");
  return {
    ...EMPTY_DATA,
    lab: { name: LAB_NAME_MAP[lab] || EMPTY_DATA.lab.name },
  };
}

// ── Header / greeting ──────────────────────────────────────────────────────
function populateHeader(data) {
  const name = data.user?.name || "Lab Director";
  const initials = name
    .split(" ")
    .map((w) => w[0])
    .filter(Boolean)
    .join("")
    .toUpperCase()
    .slice(0, 2) || "LD";

  setText("ld-user-name", name);
  setText("ld-greeting", name.split(" ")[0] || "Director");
  setText("ld-lab-name", data.lab?.name || "Your Lab");
  setText("ld-avatar", initials);
}

// ── KPI cards ──────────────────────────────────────────────────────────────
function renderKPI(kpi) {
  const grid = document.getElementById("ld-kpi-grid");
  if (!grid) return;
  if (!kpi?.length) {
    grid.innerHTML = '<div class="ld-empty">No KPIs available.</div>';
    return;
  }
  grid.innerHTML = kpi
    .map(
      (k) => `
    <div class="ld-kpi-card">
      <span class="ld-kpi-label">${escapeHtml(k.label)}</span>
      <span class="ld-kpi-value">${escapeHtml(String(k.value))}</span>
      ${k.sub ? `<span class="ld-kpi-sub">${escapeHtml(k.sub)}</span>` : ""}
    </div>`,
    )
    .join("");
}

// ── Overview previews (small lists shown on the Overview tab) ──────────────
function renderOverviewPreviews(data) {
  const pending = (data.pendingAssignments || []).slice(0, 3);
  const pendingEl = document.getElementById("ld-pending-preview");
  if (pendingEl) {
    pendingEl.innerHTML = pending.length
      ? pending
          .map(
            (p) => `
        <div class="ld-list-item">
          <div class="ld-list-item-main">
            <span class="ld-list-item-title">${escapeHtml(p.title)}</span>
            <span class="ld-list-item-meta">${escapeHtml(p.author || "")} · ${p.submittedAt ? formatRelative(p.submittedAt) : ""}</span>
          </div>
          <button class="ld-btn secondary">Assign</button>
        </div>`,
          )
          .join("")
      : '<div class="ld-empty">Nothing to assign right now.</div>';
  }

  const reviews = (data.activeReviews || []).slice(0, 3);
  const reviewsEl = document.getElementById("ld-deadlines-preview");
  if (reviewsEl) {
    reviewsEl.innerHTML = reviews.length
      ? reviews
          .map(
            (r) => `
        <div class="ld-list-item">
          <div class="ld-list-item-main">
            <span class="ld-list-item-title">${escapeHtml(r.title)}</span>
            <span class="ld-list-item-meta">Reviewer: ${escapeHtml(r.reviewer || "—")} · Due ${r.dueAt ? formatRelative(r.dueAt) : "—"}</span>
          </div>
          <span class="ld-status-badge ${escapeHtml(r.status || "under_review")}">${escapeHtml((r.status || "under_review").replace(/_/g, " "))}</span>
        </div>`,
          )
          .join("")
      : '<div class="ld-empty">No active reviews yet.</div>';
  }
}

// ── Lab members table ──────────────────────────────────────────────────────
function renderMembers(members) {
  const tbody = document.getElementById("ld-members-tbody");
  const empty = document.getElementById("ld-members-empty");
  if (!tbody) return;

  if (!members?.length) {
    tbody.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }

  empty?.classList.add("hidden");
  tbody.innerHTML = members
    .map(
      (m) => `
    <tr>
      <td>${escapeHtml(m.name)}</td>
      <td><span class="ld-role-tag ${escapeHtml(m.role || "author")}">${escapeHtml(m.role || "author")}</span></td>
      <td>${m.activeReviews ?? 0}</td>
      <td>${m.papersAuthored ?? 0}</td>
      <td>${m.avgScore != null ? Number(m.avgScore).toFixed(1) : "—"}</td>
      <td>${m.lastActivity ? formatRelative(m.lastActivity) : "—"}</td>
    </tr>`,
    )
    .join("");
}

// ── Pending assignments list ───────────────────────────────────────────────
function renderPendingAssignments(items) {
  const list = document.getElementById("ld-pending-list");
  if (!list) return;
  if (!items?.length) {
    list.innerHTML = '<div class="ld-empty">No papers awaiting reviewer assignment.</div>';
    return;
  }
  list.innerHTML = items
    .map(
      (p) => `
    <div class="ld-list-item">
      <div class="ld-list-item-main">
        <span class="ld-list-item-title">${escapeHtml(p.title)}</span>
        <span class="ld-list-item-meta">${escapeHtml(p.author || "—")} · Submitted ${p.submittedAt ? formatRelative(p.submittedAt) : "—"}</span>
      </div>
      <button class="ld-btn">Assign Reviewer</button>
    </div>`,
    )
    .join("");
}

// ── Active reviews list ────────────────────────────────────────────────────
function renderActiveReviews(items) {
  const list = document.getElementById("ld-active-reviews-list");
  if (!list) return;
  if (!items?.length) {
    list.innerHTML = '<div class="ld-empty">No reviews are currently in progress.</div>';
    return;
  }
  list.innerHTML = items
    .map(
      (r) => `
    <div class="ld-list-item">
      <div class="ld-list-item-main">
        <span class="ld-list-item-title">${escapeHtml(r.title)}</span>
        <span class="ld-list-item-meta">Reviewer: ${escapeHtml(r.reviewer || "—")} · Due ${r.dueAt ? formatRelative(r.dueAt) : "—"}</span>
      </div>
      <span class="ld-status-badge ${escapeHtml(r.status || "under_review")}">${escapeHtml((r.status || "under_review").replace(/_/g, " "))}</span>
    </div>`,
    )
    .join("");
}

// ── Lab papers table ───────────────────────────────────────────────────────
function renderLabPapers(papers) {
  const tbody = document.getElementById("ld-papers-tbody");
  const empty = document.getElementById("ld-papers-empty");
  if (!tbody) return;

  if (!papers?.length) {
    tbody.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }

  empty?.classList.add("hidden");
  tbody.innerHTML = papers
    .map(
      (p) => `
    <tr>
      <td title="${escapeHtml(p.title)}" style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escapeHtml(p.title)}</td>
      <td>${escapeHtml(p.author || "—")}</td>
      <td><span class="ld-status-badge ${escapeHtml(p.status || "submitted")}">${escapeHtml((p.status || "submitted").replace(/_/g, " "))}</span></td>
      <td>${escapeHtml(p.version || "—")}</td>
      <td>${p.submittedAt ? new Date(p.submittedAt).toLocaleDateString() : "—"}</td>
      <td>${p.score != null ? `${p.score}/5` : "—"}</td>
    </tr>`,
    )
    .join("");
}

// ── Activity feed ──────────────────────────────────────────────────────────
function renderActivity(items) {
  const list = document.getElementById("ld-activity-list");
  if (!list) return;
  if (!items?.length) {
    list.innerHTML = '<div class="ld-empty">No lab activity recorded yet.</div>';
    return;
  }
  list.innerHTML = items
    .map(
      (a) => `
    <div class="ld-activity-item">
      <span class="ld-activity-dot"></span>
      <div class="ld-activity-text">
        <div class="ld-activity-title">${escapeHtml(a.title)}</div>
        <div class="ld-activity-meta">${escapeHtml(a.details || "")}</div>
      </div>
      <span class="ld-activity-time">${a.timestamp ? formatRelative(a.timestamp) : ""}</span>
    </div>`,
    )
    .join("");
}

// ── Messages ───────────────────────────────────────────────────────────────
let selectedThreadId = null;

function renderMessages(threads) {
  const list = document.getElementById("ld-thread-items");
  const badge = document.getElementById("ld-messages-badge");
  const search = document.getElementById("ld-thread-search");

  if (!list) return;

  const normalized = Array.isArray(threads) ? threads : [];
  const unreadCount = normalized.reduce((n, t) => n + (t.unread ? 1 : 0), 0);
  if (badge) {
    badge.textContent = String(unreadCount);
    badge.classList.toggle("hidden", unreadCount === 0);
  }

  function renderThreadItems(items) {
    if (!items.length) {
      list.innerHTML = '<div class="ld-empty">No conversations yet.</div>';
      return;
    }
    list.innerHTML = items
      .map(
        (t) => `
      <div class="ld-thread-item ${t.id === selectedThreadId ? "active" : ""}" data-ld-thread="${escapeHtml(t.id)}">
        <div class="ld-thread-top">
          <span class="ld-thread-name">${escapeHtml(t.name)}${t.unread ? '<span class="ld-thread-unread"></span>' : ""}</span>
          <span class="ld-thread-time">${t.updatedAt ? formatRelative(t.updatedAt) : ""}</span>
        </div>
        <div class="ld-thread-preview">${escapeHtml(t.preview || "")}</div>
      </div>`,
      )
      .join("");
    list.querySelectorAll("[data-ld-thread]").forEach((el) => {
      el.addEventListener("click", () => openThread(el.dataset.ldThread));
    });
  }

  renderThreadItems(normalized);

  if (search) {
    const clone = search.cloneNode(true);
    search.parentNode.replaceChild(clone, search);
    clone.addEventListener("input", (e) => {
      const q = e.target.value.trim().toLowerCase();
      const filtered = normalized.filter(
        (t) =>
          t.name.toLowerCase().includes(q) ||
          (t.preview || "").toLowerCase().includes(q),
      );
      renderThreadItems(filtered);
    });
  }

  // Composer — disabled until backend wires up sending
  const form = document.getElementById("ld-conv-form");
  if (form) {
    const clone = form.cloneNode(true);
    form.parentNode.replaceChild(clone, form);
    clone.addEventListener("submit", (e) => {
      e.preventDefault();
      // TODO(backend-integration): POST new message to /messages/:threadId
    });
  }
}

function openThread(threadId) {
  if (!currentData) return;
  const thread = (currentData.threads || []).find((t) => t.id === threadId);
  selectedThreadId = threadId;

  document
    .querySelectorAll("#ld-thread-items [data-ld-thread]")
    .forEach((el) => el.classList.toggle("active", el.dataset.ldThread === threadId));

  setText("ld-conv-title", thread?.name || "Conversation");
  setText("ld-conv-sub", thread?.subtitle || "");

  const body = document.getElementById("ld-conv-body");
  if (body) {
    const messages = thread?.messages || [];
    body.innerHTML = messages.length
      ? messages
          .map(
            (m) => `
        <div class="ld-msg ${m.direction === "outgoing" ? "outgoing" : "incoming"}">
          ${escapeHtml(m.text)}
          <span class="ld-msg-time">${m.timestamp ? formatRelative(m.timestamp) : ""}</span>
        </div>`,
          )
          .join("")
      : '<div class="ld-empty">No messages in this conversation yet.</div>';
    body.scrollTop = body.scrollHeight;
  }

  const input = document.getElementById("ld-conv-input");
  const send = document.getElementById("ld-conv-send");
  if (input) input.disabled = !thread;
  if (send) send.disabled = !thread;
}

// ── Settings ───────────────────────────────────────────────────────────────
function wireSettingsForms(user, lab) {
  // Prefill profile
  const nameInput = document.getElementById("ld-set-name");
  const emailInput = document.getElementById("ld-set-email");
  const labInput = document.getElementById("ld-set-lab");
  if (nameInput) nameInput.value = user?.name || "";
  if (emailInput) emailInput.value = user?.email || "";
  if (labInput) labInput.value = lab?.name || "";

  // All submits are no-ops until backend wires up settings endpoints.
  [
    "ld-profile-form",
    "ld-security-form",
    "ld-2fa-form",
    "ld-lab-form",
    "ld-assign-form",
    "ld-blind-form",
    "ld-ai-form",
    "ld-template-form",
    "ld-channels-form",
    "ld-notif-form",
    "ld-reminders-form",
    "ld-extension-form",
    "ld-visibility-form",
  ].forEach((id) => {
    const form = document.getElementById(id);
    if (!form) return;
    const clone = form.cloneNode(true);
    form.parentNode.replaceChild(clone, form);
    clone.addEventListener("submit", (e) => {
      e.preventDefault();
      // TODO(backend-integration): POST to the matching settings endpoint.
    });
  });
}

// ── Sidebar navigation ─────────────────────────────────────────────────────
function initSidebarNav() {
  const links = document.querySelectorAll("#lab-director-page .sidebar-link[data-ld-section]");
  links.forEach((link) => {
    const clone = link.cloneNode(true);
    link.parentNode.replaceChild(clone, link);
    clone.addEventListener("click", () => {
      const section = clone.dataset.ldSection;
      document
        .querySelectorAll("#lab-director-page .sidebar-link[data-ld-section]")
        .forEach((l) => l.classList.remove("active"));
      clone.classList.add("active");

      document
        .querySelectorAll("#lab-director-page .dash-section")
        .forEach((s) => s.classList.add("hidden"));
      const target = document.getElementById(`ld-section-${section}`);
      if (target) {
        target.classList.remove("hidden");
        target.style.animation = "none";
        // eslint-disable-next-line no-void
        void target.offsetHeight;
        target.style.animation = "";
      }
      setText("ld-topbar-title", clone.querySelector("span")?.textContent || "");
      document.getElementById("ld-sidebar")?.classList.remove("open");
    });
  });
}

function initSidebarToggle() {
  const btn = document.getElementById("ld-sidebar-toggle");
  const sidebar = document.getElementById("ld-sidebar");
  if (!btn || !sidebar) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);
  clone.addEventListener("click", () => {
    sidebar.classList.toggle("open");
    sidebar.classList.toggle("collapsed");
  });
}

function initThemeToggle() {
  const btn = document.getElementById("ld-theme-toggle");
  if (!btn) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);

  function syncIcons() {
    const isDark = currentTheme() === "dark";
    document.getElementById("ld-icon-sun")?.classList.toggle("hidden", isDark);
    document.getElementById("ld-icon-moon")?.classList.toggle("hidden", !isDark);
  }
  syncIcons();

  clone.addEventListener("click", () => {
    toggleTheme();
    syncIcons();
  });
}

// ── Logout ─────────────────────────────────────────────────────────────────
function wireLogout(onLogout) {
  const btn = document.getElementById("ld-logout-btn");
  if (!btn) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);
  clone.addEventListener("click", () => {
    clearToken();
    localStorage.removeItem("ui_role");
    document.getElementById("lab-director-page")?.classList.add("hidden");
    document.getElementById("auth-page")?.classList.remove("hidden");
    if (window.gsap) {
      gsap.from(".auth-logo", { y: -20, opacity: 0, duration: 0.6, ease: "power3.out" });
      gsap.from(".auth-card", { y: 40, opacity: 0, duration: 0.8, ease: "power3.out", delay: 0.05 });
    }
    if (onLogout) onLogout();
  });
}

// ── Helpers ────────────────────────────────────────────────────────────────
function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}

function formatRelative(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diff = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diff < 0) {
    // Future date — show relative future
    const abs = Math.abs(diff);
    if (abs < 3600) return `in ${Math.floor(abs / 60)}m`;
    if (abs < 86400) return `in ${Math.floor(abs / 3600)}h`;
    if (abs < 604800) return `in ${Math.floor(abs / 86400)}d`;
    return date.toLocaleDateString();
  }
  if (diff < 60) return "Just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 604800) return `${Math.floor(diff / 86400)}d ago`;
  return date.toLocaleDateString();
}
