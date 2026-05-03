// ---------------------------------------------------------------------------
// lab-director-dashboard.js — Lab Director (Coordinator) dashboard controller
//
// This dashboard is rendered when the user signs in with "Lab Coordinator"
// selected on the login form. It currently runs on mock/empty-state data;
// swap `loadLabDirectorData()` out for a real API call once the backend
// endpoint is available.
// ---------------------------------------------------------------------------
import Chart from "chart.js/auto";
import { clearToken } from "../services/auth.js";
import { apiRequest } from "../services/api.js";
import { toggleTheme, currentTheme, colorblindKey } from "../components/theme.js";
import { showLabManagement } from "./lab-management.js";
import { showVenueManagement } from "./venue-management.js";
import { showAssignmentManagement, preSelectPaper } from "./assignment-management.js";
import { mountLabSwitcher } from "../components/lab-switcher.js";
import { showPaperDetails } from "./paper-details.js";
import {
  getCurrentUser,
  getCurrentLab,
  getLabMembers,
  getLabPapers,
  getLabStats,
  getLabAssignments,
  getLabCharts,
  createInvitation,
  forceAssignReviewer,
} from "../services/lab-api.js";

function staggerItems(container, selector) {
  if (!window.gsap) return;
  const items = container.querySelectorAll(selector);
  if (!items.length) return;
  gsap.from(items, {
    opacity: 0,
    y: 6,
    duration: 0.22,
    stagger: 0.04,
    ease: "power2.out",
    clearProps: "opacity,transform",
  });
}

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
    { label: "On-time Reviews", value: "—", sub: "Submitted by deadline" },
  ],
  members: [],
  pendingAssignments: [],
  deadlinesAndExtensions: [],
  papers: [],
  activities: [],
  threads: [],
};

let currentData = null;
let _paperStatusChart = null;
let _reviewerPointsChart = null;
let _workloadChart = null;
let _totalPapersChart = null;

// ── Public entry point ─────────────────────────────────────────────────────
export async function showLabDirectorDashboard(onLogout, onSwitchLab) {
  document.getElementById("welcome-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");
  document.getElementById("dashboard-page")?.classList.add("hidden");
  document.getElementById("lab-director-page")?.classList.remove("hidden");

  currentData = await loadLabDirectorData();

  populateHeader(currentData);
  populateTopbarLab();
  renderKPI(currentData.kpi);
  renderOverviewCharts(currentData.charts);
  renderOverviewPreviews(currentData);
  renderPendingAssignments(currentData.pendingAssignments);
  renderDeadlinesAndExtensions(currentData.deadlinesAndExtensions);
  renderLabPapers(currentData.papers);
  wireSettingsForms();
  initProfile(currentData.user, currentData.lab, currentData.charts);

  initSidebarNav();
  initLdPopStateNav();
  document
    .querySelector("#lab-director-page .sidebar-logo")
    ?.addEventListener("click", () => navigateToLdSection("overview"));
  initSidebarToggle();
  initThemeToggle();
  initProfileDropdown(currentData.user, currentData.lab, onSwitchLab);
  wireLogout(onLogout);
  wireSwitchLab(onSwitchLab);
}

let _ldProfileDropdownAbort = null;

function initProfileDropdown(user, lab, onSwitchLab) {
  const btn = document.getElementById("ld-profile-btn");
  const dropdown = document.getElementById("ld-profile-dropdown");
  if (!btn || !dropdown) return;

  // Clone to drop old listeners
  const newBtn = btn.cloneNode(true);
  btn.parentNode.replaceChild(newBtn, btn);

  newBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    dropdown.classList.toggle("hidden");
  });

  if (_ldProfileDropdownAbort) _ldProfileDropdownAbort.abort();
  _ldProfileDropdownAbort = new AbortController();
  document.addEventListener(
    "click",
    (e) => {
      if (!dropdown.contains(e.target) && e.target !== newBtn) {
        dropdown.classList.add("hidden");
      }
    },
    { signal: _ldProfileDropdownAbort.signal }
  );

  const labName = localStorage.getItem("active_lab_name") || lab?.name || "Lab";
  const activeLabId = localStorage.getItem("active_lab_id");
  const labsDir = user.labs || [];
  const labItemsDir = labsDir.length
    ? labsDir
        .map((l) => {
          const isActive = l.lab_id === activeLabId;
          const role = l.is_director ? "Coordinator" : "Member";
          return `<button class="pdd-lab-item pdd-lab-btn ${isActive ? "active" : ""}" data-lab-id="${l.lab_id}" data-lab-name="${escapeHtml(l.name || "")}" data-is-dir="${l.is_director ? "1" : "0"}">
          <span class="pdd-lab-dot"></span>
          <span class="pdd-lab-text">
            <span class="pdd-lab-item-name">${escapeHtml(l.name || "Unnamed lab")}</span>
            <span class="pdd-lab-item-role">${role}${isActive ? " · current" : ""}</span>
          </span>
        </button>`;
        })
        .join("")
    : `<div class="pdd-empty">No labs.</div>`;

  const displayName = user.name || user.email || "Lab Director";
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
      <button id="ld-gen-code-btn" class="btn btn-primary pdd-btn">
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="margin-right:6px;flex-shrink:0;"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>
        Generate Invite Code
      </button>
    </div>
    <div id="ld-invite-result" class="pdd-invite-result hidden"></div>
  `;

  dropdown.querySelectorAll(".pdd-lab-btn").forEach((el) => {
    el.addEventListener("click", () => {
      localStorage.setItem("active_lab_id", el.dataset.labId);
      localStorage.setItem("active_lab_name", el.dataset.labName);
      localStorage.setItem("active_lab_is_director", el.dataset.isDir);
      dropdown.classList.add("hidden");
      if (onSwitchLab) onSwitchLab();
    });
  });

  document.getElementById("ld-gen-code-btn")?.addEventListener("click", async () => {
    const genBtn = document.getElementById("ld-gen-code-btn");
    const result = document.getElementById("ld-invite-result");
    genBtn.disabled = true;
    genBtn.textContent = "Generating...";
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
      result.querySelector(".pdd-copy-btn")?.addEventListener("click", (evt) => {
        navigator.clipboard.writeText(evt.target.dataset.val);
        evt.target.textContent = "Copied!";
        setTimeout(() => {
          evt.target.textContent = "Copy";
        }, 2000);
      });
    } catch (err) {
      result.classList.remove("hidden");
      result.innerHTML = `<div class="pdd-error">${escapeHtml(err.message || "Failed to generate code")}</div>`;
    } finally {
      genBtn.disabled = false;
      genBtn.textContent = "Generate Invite Code";
    }
  });
}

// ── Data loader (swap for real API when backend is ready) ─────────────────
async function loadLabDirectorData() {
  try {
    const [user, lab, membersRes, papersArr, stats, assignments, charts] = await Promise.all([
      getCurrentUser().catch(() => null),
      getCurrentLab().catch(() => null),
      getLabMembers().catch(() => ({ members: [] })),
      getLabPapers().catch(() => []),
      getLabStats().catch(() => null),
      getLabAssignments().catch(() => []),
      getLabCharts().catch(() => null),
    ]);

    const members = (membersRes.members || []).map((m) => ({
      name: m.full_name || m.email,
      role: m.is_director ? "Director" : "Member",
      is_director: m.is_director,
      activeReviews: 0,
      papersAuthored: 0,
      avgScore: null,
      lastActivity: m.joined_at,
    }));

    const papers = (papersArr || []).map((p) => ({
      paper_id: p.paper_id,
      title: p.title,
      author: "—",
      status: p.display_status || p.status,
      reviewer_name: p.reviewer_name || null,
      reviewers: p.reviewers || [],
      decline_info: p.decline_info || null,
      extension_days: p.extension_days || null,
      version: p.version || "v1",
      submittedAt: p.submitted_at,
      score: null,
    }));

    const pendingAssignments = computePendingAssignments(papersArr, assignments);

    // Paper status distribution — count by the display_status already resolved above
    const _statusMap = {};
    for (const p of papers) {
      _statusMap[p.status] = (_statusMap[p.status] || 0) + 1;
    }
    const paperStatusData = Object.entries(_statusMap)
      .map(([status, count]) => ({ status, count }))
      .sort((a, b) => b.count - a.count);

    const reviewerMap = {};
    for (const rp of charts?.reviewer_points ?? []) {
      reviewerMap[rp.user_id] = rp.reviews_completed || 0;
    }

    const chartsData = {
      paper_status: paperStatusData,
      reviewer_points: charts?.reviewer_points ?? [],
      workload: (membersRes.members || []).map((m) => ({
        name: m.full_name || m.email || "Unknown",
        workload: m.current_workload || 0,
      })),
      total_papers: (membersRes.members || [])
        .map((m) => ({
          name: m.full_name || m.email || "Unknown",
          review_done: reviewerMap[String(m.user_id)] || 0,
          published: m.published_papers_count || 0,
        }))
        .filter((d) => d.review_done > 0 || d.published > 0)
        .sort((a, b) => b.review_done + b.published - (a.review_done + a.published)),
    };

    // Build set of paper_ids whose review process is fully done
    const reviewDonePaperIds = new Set(
      (papersArr || [])
        .filter((p) => (p.display_status || p.status) === "review_done")
        .map((p) => String(p.paper_id))
    );

    const now = Date.now();
    const sevenDays = 7 * 24 * 60 * 60 * 1000;
    const deadlinesAndExtensions = (assignments || [])
      .filter((a) => {
        if (reviewDonePaperIds.has(String(a.paper_id))) return false;
        if (a.status === "extension_requested") return true;
        if (a.status === "in_progress" || a.status === "pending") {
          if (a.deadline) {
            const dl = new Date(a.deadline).getTime();
            return dl - now <= sevenDays && dl >= now;
          }
        }
        return false;
      })
      .sort((a, b) => {
        // Extension requests first, then sort by deadline ascending
        if (a.status === "extension_requested" && b.status !== "extension_requested") return -1;
        if (b.status === "extension_requested" && a.status !== "extension_requested") return 1;
        return new Date(a.deadline || 0) - new Date(b.deadline || 0);
      })
      .map((a) => ({
        assignment_id: a.assignment_id,
        paper_id: a.paper_id,
        title: a.title,
        reviewer: a.reviewer_name || a.reviewer_email || "—",
        deadline: a.deadline,
        status: a.status,
        extension_days: a.extension_days,
        extension_reason: a.extension_reason,
      }));

    const kpi = [
      { label: "Lab Members", value: stats?.member_count ?? "—", sub: "Active researchers" },
      {
        label: "Papers in Review",
        value: stats?.pending_reviews ?? "—",
        sub: "Currently under review",
      },
      { label: "Total Papers", value: stats?.total_papers ?? "—", sub: "In this lab" },
      { label: "Active Invitations", value: stats?.active_invitations ?? "—", sub: "Pending use" },
      {
        label: "On-time Reviews",
        value: stats?.on_time_reviews ?? "—",
        sub: "Submitted by deadline",
      },
    ];

    return {
      ...EMPTY_DATA,
      user: user
        ? { name: user.full_name, email: user.email, labs: user.labs || [], _raw: user }
        : EMPTY_DATA.user,
      lab: lab ? { name: lab.name, _raw: lab } : EMPTY_DATA.lab,
      kpi,
      members,
      papers,
      pendingAssignments,
      deadlinesAndExtensions,
      charts: chartsData,
    };
  } catch {
    return EMPTY_DATA;
  }
}

// ── Header / greeting ──────────────────────────────────────────────────────
function populateHeader(data) {
  const name = data.user?.name || "Lab Director";
  const initials =
    name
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

function populateTopbarLab() {
  const labName = localStorage.getItem("active_lab_name") || currentData?.lab?.name || "Lab";
  const isDir = localStorage.getItem("active_lab_is_director") === "1";
  const role = isDir ? "Lab Coordinator" : "Author";
  setText("ld-topbar-lab", labName);
  setText("ld-topbar-role", role);
}

function wireSwitchLab(onSwitchLab) {
  mountLabSwitcher("ld-switch-lab-btn", {
    onLabSelected: () => {
      if (onSwitchLab) onSwitchLab();
    },
    showJoin: false,
  });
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
    </div>`
    )
    .join("");
}

// ── Pending assignments helpers ────────────────────────────────────────────

function computePendingAssignments(papersArr, assignments) {
  // Papers never touched by any assignment
  const allAssignedPaperIds = new Set((assignments || []).map((a) => String(a.paper_id)));
  const unassignedPapers = (papersArr || [])
    .filter((p) => !allAssignedPaperIds.has(String(p.paper_id)))
    .map((p) => ({
      paper_id: p.paper_id,
      assignment_id: null,
      title: p.title,
      assignmentStatus: "waiting",
      reviewerName: null,
      submittedAt: p.submitted_at,
    }));

  // All declined assignments — show regardless of whether the same paper
  // has other active reviewers. A decline always needs coordinator action.
  // Deduplicate by paper_id — keep the most recent decline per paper.
  const declinedMap = {};
  (assignments || [])
    .filter((a) => a.status === "declined")
    .forEach((a) => {
      declinedMap[String(a.paper_id)] = {
        paper_id: a.paper_id,
        assignment_id: a.assignment_id,
        title: a.title,
        assignmentStatus: "declined",
        reviewerName: a.reviewer_name || a.reviewer_email || null,
        submittedAt: a.created_at,
      };
    });

  return [...unassignedPapers, ...Object.values(declinedMap)];
}

async function refreshPendingAssignments() {
  try {
    const [papersArr, assignments] = await Promise.all([
      getLabPapers().catch(() => []),
      getLabAssignments().catch(() => []),
    ]);
    const pendingAssignments = computePendingAssignments(papersArr, assignments);
    if (currentData) currentData.pendingAssignments = pendingAssignments;
    renderPendingAssignments(pendingAssignments);
    renderOverviewPreviews({ ...(currentData || {}), pendingAssignments });
  } catch (err) {
    console.error("[lab-director] refreshPendingAssignments failed:", err);
  }
}

// ── Overview previews (small lists shown on the Overview tab) ──────────────
function renderOverviewPreviews(data) {
  const pending = (data.pendingAssignments || []).slice(0, 3);
  const pendingEl = document.getElementById("ld-pending-preview");
  if (pendingEl) {
    pendingEl.innerHTML = pending.length
      ? pending
          .map((p) => {
            const isDeclined = p.assignmentStatus === "declined";
            const badgeClass = isDeclined ? "declined" : "pending";
            const badgeLabel = isDeclined ? "Declined" : "Waiting";
            const meta =
              isDeclined && p.reviewerName
                ? `Declined by ${escapeHtml(p.reviewerName)}`
                : p.submittedAt
                  ? formatRelative(p.submittedAt)
                  : "";
            return `
        <div class="ld-list-item">
          <div class="ld-list-item-main">
            <span class="ld-list-item-title">${escapeHtml(p.title)}</span>
            <span class="ld-list-item-meta">${meta}</span>
          </div>
          <div style="display:flex; align-items:center; gap:8px;">
            <span class="ld-status-badge ${badgeClass}">${badgeLabel}</span>
            ${isDeclined ? `<button class="ld-btn secondary ov-force-btn" data-assignment-id="${p.assignment_id}" data-reviewer-name="${escapeAttr(p.reviewerName || "this reviewer")}" style="padding:4px 8px;font-size:0.75rem;">Force Assign</button>` : ""}
            <button class="ld-btn ov-assign-btn" data-paper-id="${p.paper_id}" data-paper-title="${escapeAttr(p.title)}" style="padding: 4px 8px; font-size: 0.75rem;">Assign Reviewer</button>
          </div>
        </div>`;
          })
          .join("")
      : '<div class="ld-empty">Nothing to assign right now.</div>';

    pendingEl.querySelectorAll(".ov-assign-btn").forEach((btn) => {
      btn.addEventListener("click", () => navigateToAssignReviewer(btn.dataset.paperId));
    });

    pendingEl.querySelectorAll(".ov-force-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const name = btn.dataset.reviewerName;
        if (
          !confirm(
            `Force-assign this paper back to ${name}? They will receive it as a mandatory review task.`
          )
        )
          return;
        btn.disabled = true;
        try {
          await forceAssignReviewer(btn.dataset.assignmentId);
          await refreshPendingAssignments();
        } catch (err) {
          alert(err.message || "Failed to force assign.");
          btn.disabled = false;
        }
      });
    });
  }

  const dlItems = (data.deadlinesAndExtensions || []).slice(0, 3);
  const reviewsEl = document.getElementById("ld-deadlines-preview");
  if (reviewsEl) {
    reviewsEl.innerHTML = dlItems.length
      ? dlItems.map((r) => _deadlineItemHtml(r)).join("")
      : '<div class="ld-empty">No approaching deadlines or extension requests.</div>';
    _wireExtButtons(reviewsEl);
  }
}

async function refreshLabPapers() {
  try {
    const papersArr = await getLabPapers();
    const papers = (papersArr || []).map((p) => ({
      paper_id: p.paper_id,
      title: p.title,
      status: p.display_status || p.status,
      reviewer_name: p.reviewer_name || null,
      reviewers: p.reviewers || [],
      decline_info: p.decline_info || null,
      extension_days: p.extension_days || null,
      version: p.version || "v1",
      submittedAt: p.submitted_at,
      venueName: p.venue_name || null,
      authorName: p.author_name || null,
    }));
    renderLabPapers(papers);
  } catch (err) {
    console.error("[lab-director] refreshLabPapers failed:", err);
  }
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
    .map((p) => {
      const isDeclined = p.assignmentStatus === "declined";
      const badge = isDeclined
        ? `<span class="ld-status-badge declined">Declined</span>`
        : `<span class="ld-status-badge pending">Waiting</span>`;
      const meta =
        isDeclined && p.reviewerName
          ? `Declined by ${escapeHtml(p.reviewerName)}`
          : `Submitted ${p.submittedAt ? formatRelative(p.submittedAt) : "—"}`;
      return `
      <div class="ld-list-item">
        <div class="ld-list-item-main">
          <span class="ld-list-item-title">${escapeHtml(p.title)}</span>
          <span class="ld-list-item-meta">${meta}</span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          ${badge}
          ${isDeclined ? `<button class="ld-btn secondary ld-force-btn" data-assignment-id="${p.assignment_id}" data-reviewer-name="${escapeAttr(p.reviewerName || "this reviewer")}">Force Assign</button>` : ""}
          <button class="ld-btn ld-pending-assign-btn" data-paper-id="${p.paper_id}" data-paper-title="${escapeAttr(p.title)}">Assign Reviewer</button>
        </div>
      </div>`;
    })
    .join("");

  list.querySelectorAll(".ld-pending-assign-btn").forEach((btn) => {
    btn.addEventListener("click", () => navigateToAssignReviewer(btn.dataset.paperId));
  });

  list.querySelectorAll(".ld-force-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const name = btn.dataset.reviewerName;
      if (
        !confirm(
          `Force-assign this paper back to ${name}? They will receive it as a mandatory review task.`
        )
      )
        return;
      btn.disabled = true;
      try {
        await forceAssignReviewer(btn.dataset.assignmentId);
        await refreshPendingAssignments();
      } catch (err) {
        alert(err.message || "Failed to force assign.");
        btn.disabled = false;
      }
    });
  });
}

// ── Deadline item HTML helper (shared by preview card and full section) ───────
function _computeRequestedDate(deadline, extensionDays) {
  if (!deadline || !extensionDays) return null;
  const d = new Date(deadline);
  d.setDate(d.getDate() + extensionDays);
  return d;
}

function _isoToLocalDate(iso) {
  if (!iso) return null;
  const [y, m, d] = String(iso).split("T")[0].split("-").map(Number);
  return new Date(y, m - 1, d);
}

function _deadlineItemHtml(r) {
  const isExt = r.status === "extension_requested";
  const deadlineLocal = r.deadline ? _isoToLocalDate(r.deadline) : null;
  const badge = isExt
    ? `<span class="ld-status-badge extension_requested">Extension Requested</span>`
    : `<span class="ld-status-badge in_progress">Due ${deadlineLocal ? formatRelative(deadlineLocal.toISOString()) : "—"}</span>`;

  let meta;
  let actions;
  if (isExt) {
    const reqDate = _computeRequestedDate(r.deadline, r.extension_days);
    const reqDateStr = reqDate ? reqDate.toLocaleDateString() : "—";
    const reqDateISO = reqDate
      ? `${reqDate.getFullYear()}-${String(reqDate.getMonth() + 1).padStart(2, "0")}-${String(reqDate.getDate()).padStart(2, "0")}`
      : "";
    const _n = new Date();
    const today = `${_n.getFullYear()}-${String(_n.getMonth() + 1).padStart(2, "0")}-${String(_n.getDate()).padStart(2, "0")}`;
    meta = `Reviewer: ${escapeHtml(r.reviewer)} · Requested until ${reqDateStr}${r.extension_reason ? " · " + escapeHtml(r.extension_reason) : ""}`;
    actions = `
      <input type="date" class="ld-input ld-ext-date-input" value="${reqDateISO}" min="${today}" style="padding:3px 6px;font-size:.75rem;height:28px;width:136px;" />
      <button class="ld-btn ld-ext-accept-btn" data-id="${r.assignment_id}" style="padding:4px 8px;font-size:.75rem;">Accept</button>
      <button class="ld-btn secondary ld-ext-reject-btn" data-id="${r.assignment_id}" style="padding:4px 8px;font-size:.75rem;">Reject</button>`;
  } else {
    meta = `Reviewer: ${escapeHtml(r.reviewer)} · Deadline: ${deadlineLocal ? deadlineLocal.toLocaleDateString() : "—"}`;
    actions = "";
  }

  return `
    <div class="ld-list-item">
      <div class="ld-list-item-main">
        <span class="ld-list-item-title">${escapeHtml(r.title)}</span>
        <span class="ld-list-item-meta">${meta}</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        ${badge}
        ${actions}
      </div>
    </div>`;
}

function _refreshDeadlinesUI(items) {
  renderDeadlinesAndExtensions(items);

  const previewEl = document.getElementById("ld-deadlines-preview");
  if (previewEl) {
    const previewItems = items.slice(0, 3);
    previewEl.innerHTML = previewItems.length
      ? previewItems.map((r) => _deadlineItemHtml(r)).join("")
      : '<div class="ld-empty">No approaching deadlines or extension requests.</div>';
    _wireExtButtons(previewEl);
  }
}

function _wireExtButtons(container) {
  container.querySelectorAll(".ld-ext-accept-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const dateInput = btn.closest(".ld-list-item")?.querySelector(".ld-ext-date-input");
      const new_deadline = dateInput?.value;
      if (!new_deadline) {
        dateInput?.focus();
        return;
      }
      btn.disabled = true;
      try {
        const { acceptExtension } = await import("../services/lab-api.js");
        await acceptExtension(btn.dataset.id, { new_deadline });
        currentData.deadlinesAndExtensions = (currentData.deadlinesAndExtensions || []).filter(
          (r) => r.assignment_id !== btn.dataset.id
        );
        _refreshDeadlinesUI(currentData.deadlinesAndExtensions);
        await _refreshAssignReviewerIfActive();
      } catch (err) {
        console.error("Failed to accept extension:", err);
        btn.disabled = false;
      }
    });
  });

  container.querySelectorAll(".ld-ext-reject-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const { rejectExtension } = await import("../services/lab-api.js");
        await rejectExtension(btn.dataset.id);
        currentData.deadlinesAndExtensions = (currentData.deadlinesAndExtensions || []).filter(
          (r) => r.assignment_id !== btn.dataset.id
        );
        _refreshDeadlinesUI(currentData.deadlinesAndExtensions);
        await _refreshAssignReviewerIfActive();
      } catch (err) {
        console.error("Failed to reject extension:", err);
        btn.disabled = false;
      }
    });
  });
}

async function _refreshAssignReviewerIfActive() {
  const section = document.getElementById("ld-section-assign-reviewer");
  if (!section || section.classList.contains("hidden")) return;
  const { showAssignmentManagement } = await import("./assignment-management.js");
  await showAssignmentManagement();
}

// ── Approaching deadlines & extension requests list ────────────────────────
function renderDeadlinesAndExtensions(items) {
  const list = document.getElementById("ld-active-reviews-list");
  if (!list) return;
  if (!items?.length) {
    list.innerHTML =
      '<div class="ld-empty">No approaching deadlines or pending extension requests.</div>';
    return;
  }
  list.innerHTML = items.map((r) => _deadlineItemHtml(r)).join("");
  _wireExtButtons(list);
}

// ── Lab papers table ───────────────────────────────────────────────────────

const _PAPER_STATUS_LABELS = {
  awaiting_assignment: "Pending Reviewer Assignment",
  pending_acceptance: "Pending Acceptance",
  in_review: "In Review",
  review_done: "Review Done",
  declined: "Declined",
  extension_requested: "Extension Requested",
  accepted: "Accepted",
  rejected: "Rejected",
};

function _paperStatusLabel(status) {
  return _PAPER_STATUS_LABELS[status] || (status || "Draft").replace(/_/g, " ");
}

let _labPapersSort = "submitted_desc";
let _cachedLabPapers = [];

function _activeReviewerCount(p) {
  const reviewers = p.reviewers || [];
  const v = p.version;
  return reviewers.filter((r) => r.status !== "declined" && (r.paper_version || "earlier") === v)
    .length;
}

function _sortLabPapers(papers, mode) {
  const arr = papers.slice();
  const cmpStr = (a, b) =>
    String(a || "").localeCompare(String(b || ""), undefined, { sensitivity: "base" });
  const tsOf = (p) => (p.submittedAt ? new Date(p.submittedAt).getTime() || 0 : 0);
  switch (mode) {
    case "submitted_asc":
      arr.sort((a, b) => tsOf(a) - tsOf(b));
      break;
    case "title_asc":
      arr.sort((a, b) => cmpStr(a.title, b.title));
      break;
    case "title_desc":
      arr.sort((a, b) => cmpStr(b.title, a.title));
      break;
    case "author_asc":
      arr.sort((a, b) => cmpStr(a.authorName, b.authorName));
      break;
    case "author_desc":
      arr.sort((a, b) => cmpStr(b.authorName, a.authorName));
      break;
    case "status":
      arr.sort((a, b) => cmpStr(_paperStatusLabel(a.status), _paperStatusLabel(b.status)));
      break;
    case "reviewers_desc":
      arr.sort((a, b) => _activeReviewerCount(b) - _activeReviewerCount(a));
      break;
    case "reviewers_asc":
      arr.sort((a, b) => _activeReviewerCount(a) - _activeReviewerCount(b));
      break;
    case "submitted_desc":
    default:
      arr.sort((a, b) => tsOf(b) - tsOf(a));
      break;
  }
  return arr;
}

function _wireLabPapersSort() {
  const sel = document.getElementById("ld-papers-sort-select");
  if (!sel || sel.dataset.wired === "1") return;
  sel.dataset.wired = "1";
  sel.value = _labPapersSort;
  sel.addEventListener("change", () => {
    _labPapersSort = sel.value;
    renderLabPapers(_cachedLabPapers);
  });
}

function renderLabPapers(papers) {
  _cachedLabPapers = papers || [];
  _wireLabPapersSort();

  const list = document.getElementById("ld-papers-list");
  const empty = document.getElementById("ld-papers-empty");
  if (!list) return;

  if (!papers?.length) {
    list.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }

  empty?.classList.add("hidden");

  papers = _sortLabPapers(papers, _labPapersSort);

  const _reviewerStatusLabel = (s) => (s || "").replace(/_/g, " ");
  const _reviewerStatusCls = (s) => {
    const map = {
      pending_acceptance: "pending",
      in_review: "in_progress",
      review_done: "review_done",
      declined: "declined",
      extension_requested: "extension_requested",
    };
    return map[s] || "pending";
  };

  // Sort version labels descending so the latest round appears first.
  // "earlier" (legacy assignments with no stamped version) sinks to the bottom.
  const _versionSortKey = (label) => {
    if (!label || label === "earlier") return -1;
    const m = String(label).match(/(\d+)/);
    return m ? parseInt(m[1], 10) : 0;
  };

  const _renderReviewerRow = (r) => {
    const assigned = r.assigned_at ? new Date(r.assigned_at).toLocaleDateString() : "—";
    const dl = r.deadline ? new Date(r.deadline).toLocaleDateString() : "—";
    const submitted = r.review_submitted_at
      ? new Date(r.review_submitted_at).toLocaleDateString()
      : "—";
    const rCls = _reviewerStatusCls(r.status);
    const rLabel = _reviewerStatusLabel(r.status);
    const forceBadge = r.is_force_assigned
      ? `<span class="lp-force-badge">Force Assigned</span>`
      : "";
    const score =
      r.evaluation_score != null
        ? `<span class="lp-score-badge" title="Author's evaluation of the reviewer">★ ${escapeHtml(Number(r.evaluation_score).toFixed(1))}</span>`
        : `<span class="lp-score-badge muted" title="Author hasn't evaluated this reviewer yet">—</span>`;
    return `
      <div class="lp-reviewer-row">
        <span class="lp-reviewer-name">${escapeHtml(r.reviewer_name || "Unknown")}</span>
        <span class="lp-reviewer-cell">${escapeHtml(assigned)}</span>
        <span class="lp-reviewer-cell">${escapeHtml(dl)}</span>
        <span class="lp-reviewer-cell">${escapeHtml(submitted)}</span>
        <span class="lp-reviewer-cell">${score}</span>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end;">
          <span class="ld-status-badge ${escapeHtml(rCls)}" style="font-size:.7rem;">${escapeHtml(rLabel)}</span>
          ${forceBadge}
        </div>
      </div>`;
  };

  list.innerHTML = papers
    .map((p) => {
      const statusKey = p.status || "awaiting_assignment";
      const statusLabel = _paperStatusLabel(statusKey);
      const uid = String(p.paper_id || "")
        .replace(/-/g, "")
        .slice(0, 12);
      const reviewers = p.reviewers || [];

      // Group reviewers by paper_version (the submission round they belong to).
      const groups = new Map();
      for (const r of reviewers) {
        const key = r.paper_version || "earlier";
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(r);
      }
      const orderedVersions = [...groups.keys()].sort(
        (a, b) => _versionSortKey(b) - _versionSortKey(a)
      );

      const versionSections = orderedVersions
        .map((vk) => {
          const isCurrent = vk === p.version;
          const isLegacy = vk === "earlier";
          const versionLabel = isLegacy ? "Earlier round" : vk;
          const tagCls = isCurrent ? "current" : isLegacy ? "legacy" : "history";
          const rows = groups.get(vk).map(_renderReviewerRow).join("");
          return `
            <div class="lp-version-block lp-version-${tagCls}">
              <div class="lp-version-head">
                <span class="lp-version-tag ${tagCls}">${escapeHtml(versionLabel)}</span>
                ${isCurrent ? `<span class="lp-version-pill">Current</span>` : ""}
              </div>
              <div class="lp-reviewer-list">
                <div class="lp-reviewer-header">
                  <span>Reviewer</span>
                  <span>Assigned</span>
                  <span>Deadline</span>
                  <span>Submitted</span>
                  <span title="Author's evaluation">Eval</span>
                  <span style="text-align:right;">Status</span>
                </div>
                ${rows}
              </div>
            </div>`;
        })
        .join("");

      const hasReviewers = reviewers.length > 0;
      const activeCount = reviewers.filter(
        (r) => r.status !== "declined" && (r.paper_version || "earlier") === p.version
      ).length;
      const reviewerCountNote = hasReviewers
        ? `<span class="lp-reviewer-count">${activeCount} reviewer${activeCount !== 1 ? "s" : ""}</span>`
        : "";
      const venuePill = p.venueName
        ? `<span class="lp-venue-pill" title="Venue">📍 ${escapeHtml(p.venueName)}</span>`
        : "";

      return `
        <div class="lp-paper-item" id="lp-paper-${uid}">
          <div class="lp-paper-header">
            <span class="lp-toggle" data-uid="${uid}">▶</span>
            <div class="lp-paper-info">
              <span class="lp-paper-title" title="${escapeAttr(p.title)}">${escapeHtml(p.title)}</span>
              <span class="lp-paper-meta">${escapeHtml(p.version || "v1")} · ${p.submittedAt ? new Date(p.submittedAt).toLocaleDateString() : "—"}${p.authorName ? ` · ${escapeHtml(p.authorName)}` : ""}</span>
            </div>
            <div class="lp-paper-right">
              ${venuePill}
              ${reviewerCountNote}
              <span class="ld-status-badge ${escapeHtml(statusKey)}">${escapeHtml(statusLabel)}</span>
              <button class="ld-btn secondary btn-view-ld-paper" data-id="${escapeAttr(String(p.paper_id))}">View</button>
            </div>
          </div>
          <div class="lp-paper-detail hidden" id="lp-detail-${uid}">
            ${hasReviewers ? versionSections : `<div class="lp-no-reviewers">No reviewers assigned yet.</div>`}
          </div>
        </div>`;
    })
    .join("");

  staggerItems(list, ".lp-paper-item");

  // Toggle expand/collapse
  list.querySelectorAll(".lp-toggle").forEach((toggle) => {
    toggle.addEventListener("click", (e) => {
      e.stopPropagation();
      const uid = toggle.dataset.uid;
      const detail = document.getElementById(`lp-detail-${uid}`);
      const isOpen = !detail.classList.contains("hidden");
      detail.classList.toggle("hidden", isOpen);
      toggle.textContent = isOpen ? "▶" : "▼";
    });
  });

  list.querySelectorAll(".lp-paper-header").forEach((header) => {
    header.addEventListener("click", (e) => {
      if (e.target.closest("button, a")) return;
      header.querySelector(".lp-toggle")?.click();
    });
  });

  list.querySelectorAll(".btn-view-ld-paper").forEach((btn) => {
    btn.addEventListener("click", () => showPaperDetails(btn.dataset.id));
  });
}

// ── Profile page ───────────────────────────────────────────────────────────
const AVATAR_KEY = "r2r_avatar";

function initProfile(user, lab, charts) {
  const raw = user?._raw || {};
  const rawLab = lab?._raw || {};

  // Populate static fields
  _pset("prof-name", raw.full_name);
  _pset("prof-email", raw.email);
  _pset("prof-lab", rawLab.name);
  _pset("prof-university", rawLab.university);
  _pset("prof-department", rawLab.department);
  _pset("prof-area", rawLab.research_area);
  _pset("prof-website", rawLab.website);

  // Populate statistics cards
  const statGrid = document.getElementById("prof-stat-grid");
  if (statGrid) {
    const totalMembers = (charts?.workload || []).length;
    const activeReviews = (charts?.workload || []).reduce((s, m) => s + (m.workload || 0), 0);
    const publishedPapers = (charts?.total_papers || []).reduce(
      (s, m) => s + (m.published || 0),
      0
    );
    const completedReviews = (charts?.total_papers || []).reduce(
      (s, m) => s + (m.review_done || 0),
      0
    );

    const statItems = [
      { label: "Total Members", value: totalMembers, sub: "Lab researchers" },
      { label: "Active Reviews", value: activeReviews, sub: "Currently assigned" },
      { label: "Published Papers", value: publishedPapers, sub: "In journals / venues" },
      { label: "Completed Reviews", value: completedReviews, sub: "Review process done" },
    ];

    statGrid.innerHTML = statItems
      .map(
        (s) => `
      <div class="ld-kpi-card">
        <span class="ld-kpi-label">${escapeHtml(s.label)}</span>
        <span class="ld-kpi-value">${s.value}</span>
        <span class="ld-kpi-sub">${escapeHtml(s.sub)}</span>
      </div>`
      )
      .join("");
  }

  // Avatar
  const avatarImg = document.getElementById("prof-avatar-img");
  const avatarInit = document.getElementById("prof-avatar-init");
  const saved = localStorage.getItem(AVATAR_KEY);
  if (saved) {
    _showAvatarPhoto(saved, avatarImg, avatarInit);
  } else {
    if (avatarInit) avatarInit.textContent = _initials(raw.full_name || user?.name || "?");
  }

  // Upload click
  const uploadBtn = document.getElementById("prof-avatar-upload");
  const fileInput = document.getElementById("prof-avatar-file");
  uploadBtn?.addEventListener("click", () => fileInput?.click());
  fileInput?.addEventListener("change", () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      const dataUrl = e.target.result;
      localStorage.setItem(AVATAR_KEY, dataUrl);
      _showAvatarPhoto(dataUrl, avatarImg, avatarInit);
    };
    reader.readAsDataURL(file);
  });
}

function _pset(id, val) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = val || "—";
  if (val) el.classList.remove("prof-empty");
  else el.classList.add("prof-empty");
}

function _initials(name) {
  return name
    .split(/\s+/)
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

function _showAvatarPhoto(dataUrl, imgEl, initEl) {
  if (imgEl) {
    imgEl.src = dataUrl;
    imgEl.classList.remove("hidden");
  }
  if (initEl) initEl.classList.add("hidden");
}

// ── Settings ───────────────────────────────────────────────────────────────
const NOTIF_KEY = "r2r_notif_prefs";
function wireSettingsForms() {
  _wireAppearance();
  _wireNotifications();
  _wireChangePassword();
  _wireDeleteAccount();
}

function _wireAppearance() {
  // Theme toggle
  const themeBtn = document.getElementById("st-theme-toggle");
  if (themeBtn) {
    _syncThemeIcons();
    themeBtn.addEventListener("click", () => {
      toggleTheme();
      _syncThemeIcons();
    });
  }
  // Color blind mode
  const cbSelect = document.getElementById("st-colorblind-select");
  if (cbSelect) {
    cbSelect.value = localStorage.getItem(colorblindKey()) || "none";
    _applyColorBlind(cbSelect.value);
    cbSelect.addEventListener("change", () => {
      const val = cbSelect.value;
      localStorage.setItem(colorblindKey(), val);
      _applyColorBlind(val);
    });
  }
}

function _syncThemeIcons() {
  const isDark = currentTheme() === "dark";
  document.getElementById("st-icon-sun")?.classList.toggle("hidden", isDark);
  document.getElementById("st-icon-moon")?.classList.toggle("hidden", !isDark);
  document.getElementById("ld-icon-sun")?.classList.toggle("hidden", isDark);
  document.getElementById("ld-icon-moon")?.classList.toggle("hidden", !isDark);
  const label = document.getElementById("st-theme-label");
  if (label) label.textContent = isDark ? "Switch to Light" : "Switch to Dark";
}

function _applyColorBlind(mode) {
  const body = document.body;
  body.removeAttribute("data-colorblind");
  if (mode && mode !== "none") body.setAttribute("data-colorblind", mode);
}

function _wireNotifications() {
  const ids = ["st-notif-email", "st-notif-submission", "st-notif-deadline", "st-notif-status"];
  const prefs = JSON.parse(localStorage.getItem(NOTIF_KEY) || "{}");
  // Default all on
  ids.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.checked = prefs[id] !== false;
    el.addEventListener("change", () => {
      const current = JSON.parse(localStorage.getItem(NOTIF_KEY) || "{}");
      current[id] = el.checked;
      localStorage.setItem(NOTIF_KEY, JSON.stringify(current));
    });
  });
}

function _wireChangePassword() {
  const form = document.getElementById("st-pw-form");
  if (!form) return;
  const msg = document.getElementById("st-pw-msg");
  const btn = document.getElementById("st-pw-btn");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const current = document.getElementById("st-pw-current")?.value || "";
    const newPw = document.getElementById("st-pw-new")?.value || "";
    const confirm = document.getElementById("st-pw-confirm")?.value || "";
    if (!current || !newPw || !confirm) {
      _showMsg(msg, "All fields are required.", "error");
      return;
    }
    if (newPw.length < 8) {
      _showMsg(msg, "New password must be at least 8 characters.", "error");
      return;
    }
    if (newPw !== confirm) {
      _showMsg(msg, "Passwords do not match.", "error");
      return;
    }
    btn.disabled = true;
    try {
      await apiRequest("/auth/users/me/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: newPw }),
      });
      form.reset();
      _showMsg(msg, "Password updated successfully.", "success");
    } catch (err) {
      _showMsg(msg, err.message || "Failed to update password.", "error");
    } finally {
      btn.disabled = false;
    }
  });
}

function _wireDeleteAccount() {
  const input = document.getElementById("st-delete-confirm");
  const btn = document.getElementById("st-delete-btn");
  const msg = document.getElementById("st-delete-msg");
  if (!input || !btn) return;

  input.addEventListener("input", () => {
    btn.disabled = input.value.trim() !== "DELETE";
  });

  btn.addEventListener("click", async () => {
    if (input.value.trim() !== "DELETE") return;
    btn.disabled = true;
    try {
      await apiRequest("/auth/users/me", { method: "DELETE" });
      clearToken();
      window.location.reload();
    } catch (err) {
      _showMsg(msg, err.message || "Failed to delete account.", "error");
      btn.disabled = false;
    }
  });
}

function _showMsg(el, text, type) {
  if (!el) return;
  el.textContent = text;
  el.className = `st-msg ${type}`;
  el.classList.remove("hidden");
  if (type === "success") setTimeout(() => el.classList.add("hidden"), 3000);
}

// ── Sidebar navigation ─────────────────────────────────────────────────────
function navigateToLdSection(section, { pushHash = true } = {}) {
  document
    .querySelectorAll("#lab-director-page .sidebar-link[data-ld-section]")
    .forEach((l) => l.classList.remove("active"));
  document
    .querySelector(`#lab-director-page .sidebar-link[data-ld-section="${section}"]`)
    ?.classList.add("active");

  document
    .querySelectorAll("#lab-director-page .dash-section")
    .forEach((s) => s.classList.add("hidden"));
  const target = document.getElementById(`ld-section-${section}`);
  if (target) {
    target.classList.remove("hidden");
    target.style.animation = "none";
    void target.offsetHeight;
    target.style.animation = "";
  }
  setText(
    "ld-topbar-title",
    document.querySelector(`#lab-director-page .sidebar-link[data-ld-section="${section}"] span`)
      ?.textContent || ""
  );
  document.getElementById("ld-sidebar")?.classList.remove("open");

  if (section === "overview") renderOverviewCharts(currentData?.charts ?? null);
  if (section === "lab-members" || section === "lab-settings") showLabManagement(section);
  if (section === "lab-papers") refreshLabPapers();
  if (section === "venues") showVenueManagement();
  if (section === "assign-reviewer") showAssignmentManagement();

  if (pushHash) {
    history.pushState({ section }, "", `#/ld/${section}`);
  } else {
    history.replaceState({ section }, "", `#/ld/${section}`);
  }
}

function initSidebarNav() {
  // Expandable Lab Management group
  const toggle = document.getElementById("ld-lab-mgmt-toggle");
  const sub = document.getElementById("ld-lab-mgmt-sub");
  if (toggle && sub) {
    const toggleClone = toggle.cloneNode(true);
    toggle.parentNode.replaceChild(toggleClone, toggle);
    toggleClone.addEventListener("click", () => {
      sub.classList.toggle("hidden");
      toggleClone.classList.toggle("expanded");
    });
  }

  // All section links (including sub-items)
  const links = document.querySelectorAll("#lab-director-page .sidebar-link[data-ld-section]");
  links.forEach((link) => {
    const clone = link.cloneNode(true);
    link.parentNode.replaceChild(clone, link);
    clone.addEventListener("click", () => navigateToLdSection(clone.dataset.ldSection));
  });

  // Restore section from hash, or fall back to default
  const hash = window.location.hash.replace(/^#\/ld\//, "");
  const validLdSections = [
    "overview",
    "assign-reviewer",
    "lab-members",
    "lab-papers",
    "lab-settings",
    "venues",
    "profile",
    "settings",
  ];
  const initial = validLdSections.includes(hash) ? hash : "overview";
  navigateToLdSection(initial, { pushHash: false });

  // Wire data-ld-nav shortcut buttons (e.g. "View all →" on overview cards)
  document.querySelectorAll("#lab-director-page [data-ld-nav]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.querySelector(
        `#lab-director-page .sidebar-link[data-ld-section="${btn.dataset.ldNav}"]`
      );
      if (target) target.click();
    });
  });
}

let _ldPopStateAbort = null;
function initLdPopStateNav() {
  if (_ldPopStateAbort) _ldPopStateAbort.abort();
  _ldPopStateAbort = new AbortController();
  const validLdSections = [
    "overview",
    "assign-reviewer",
    "lab-members",
    "lab-papers",
    "lab-settings",
    "venues",
    "profile",
    "settings",
  ];
  window.addEventListener(
    "popstate",
    () => {
      if (document.getElementById("lab-director-page")?.classList.contains("hidden")) return;
      const hash = window.location.hash.replace(/^#\/ld\//, "");
      if (validLdSections.includes(hash)) navigateToLdSection(hash, { pushHash: false });
    },
    { signal: _ldPopStateAbort.signal }
  );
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
  // Restore color-blind mode from localStorage on page load
  const saved = localStorage.getItem(colorblindKey());
  if (saved && saved !== "none") document.body.setAttribute("data-colorblind", saved);

  // Wire up the topbar theme toggle for the LD dashboard
  const btn = document.getElementById("ld-theme-toggle");
  if (btn) {
    _syncThemeIcons();
    btn.addEventListener("click", () => {
      toggleTheme();
      _syncThemeIcons();
    });
  }
}

// ── Logout ─────────────────────────────────────────────────────────────────
function wireLogout(onLogout) {
  const btn = document.getElementById("ld-logout-btn");
  if (!btn) return;
  const clone = btn.cloneNode(true);
  btn.parentNode.replaceChild(clone, btn);
  clone.addEventListener("click", () => {
    if (onLogout) onLogout();
  });
}

// ── Overview charts ────────────────────────────────────────────────────────

const _STATUS_COLORS = {
  accepted: "#22c55e",
  published: "#8b5cf6",
  rejected: "#ef4444",
  review_done: "#06b6d4",
  in_review: "#3b82f6",
  under_review: "#3b82f6",
  pending_acceptance: "#f59e0b",
  awaiting_assignment: "#f97316",
  extension_requested: "#a855f7",
  declined: "#64748b",
  submitted: "#f59e0b",
  draft: "#94a3b8",
};

const _STATUS_LABELS = {
  accepted: "Accepted",
  published: "Published",
  rejected: "Rejected",
  review_done: "Review Done",
  in_review: "In Review",
  under_review: "Under Review",
  pending_acceptance: "Pending Acceptance",
  awaiting_assignment: "Awaiting Assignment",
  extension_requested: "Extension Requested",
  declined: "Declined",
  submitted: "Submitted",
  draft: "Draft",
};

function _chartTextColor() {
  return (
    getComputedStyle(document.documentElement).getPropertyValue("--text-secondary").trim() ||
    "#64748b"
  );
}

function _chartGridColor() {
  return (
    getComputedStyle(document.documentElement).getPropertyValue("--border-card").trim() || "#e2e8f0"
  );
}

function renderOverviewCharts(charts) {
  _renderPaperStatusChart(charts?.paper_status ?? []);
  _renderReviewerPointsChart(charts?.reviewer_points ?? []);
  _renderWorkloadChart(charts?.workload ?? []);
  _renderTotalPapersChart(charts?.total_papers ?? []);
}

function _renderPaperStatusChart(data) {
  const canvas = document.getElementById("ld-chart-paper-status");
  if (!canvas) return;

  if (_paperStatusChart) {
    _paperStatusChart.destroy();
    _paperStatusChart = null;
  }

  if (!data.length) {
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = _chartTextColor();
    ctx.font = "13px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("No papers yet", canvas.width / 2, canvas.height / 2);
    return;
  }

  const labels = data.map((d) => _STATUS_LABELS[d.status] || d.status);
  const counts = data.map((d) => d.count);
  const colors = data.map((d) => _STATUS_COLORS[d.status] || "#cbd5e1");

  _paperStatusChart = new Chart(canvas, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data: counts,
          backgroundColor: colors,
          borderWidth: 2,
          borderColor: "transparent",
          hoverOffset: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "62%",
      plugins: {
        legend: {
          position: "right",
          labels: {
            color: _chartTextColor(),
            font: { size: 12, family: "Inter, sans-serif" },
            padding: 14,
            boxWidth: 12,
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.label}: ${ctx.parsed} paper${ctx.parsed !== 1 ? "s" : ""}`,
          },
        },
      },
    },
  });
}

function _renderReviewerPointsChart(data) {
  const canvas = document.getElementById("ld-chart-reviewer-points");
  if (!canvas) return;

  if (_reviewerPointsChart) {
    _reviewerPointsChart.destroy();
    _reviewerPointsChart = null;
  }

  const display = data
    .filter((d) => d.reviewer_point > 0 || d.reviews_completed > 0)
    .sort((a, b) => b.reviewer_point - a.reviewer_point);

  // Dynamically size the inner container so all bars are visible and scrollable
  const BAR_HEIGHT = 36;
  const chartHeight = Math.max(240, display.length * BAR_HEIGHT);
  const inner = canvas.closest(".ld-chart-reviewer-inner");
  if (inner) inner.style.height = chartHeight + "px";

  if (!display.length) {
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = _chartTextColor();
    ctx.font = "13px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("No reviewer points yet", canvas.width / 2, canvas.height / 2);
    return;
  }

  const labels = display.map((d) => d.name);
  const points = display.map((d) => d.reviewer_point);

  _reviewerPointsChart = new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Reviewer Points",
          data: points,
          backgroundColor: "rgba(99, 102, 241, 0.75)",
          borderColor: "rgba(99, 102, 241, 1)",
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.parsed.x.toFixed(1)} pts`,
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          grid: { color: _chartGridColor() },
          ticks: { color: _chartTextColor(), font: { size: 11, family: "Inter, sans-serif" } },
        },
        y: {
          grid: { display: false },
          ticks: { color: _chartTextColor(), font: { size: 12, family: "Inter, sans-serif" } },
        },
      },
    },
  });
}

function _renderWorkloadChart(data) {
  const canvas = document.getElementById("ld-chart-workload");
  if (!canvas) return;

  if (_workloadChart) {
    _workloadChart.destroy();
    _workloadChart = null;
  }

  const display = [...data].sort((a, b) => b.workload - a.workload);

  const BAR_HEIGHT = 36;
  const chartHeight = Math.max(200, display.length * BAR_HEIGHT);
  const inner = canvas.closest(".ld-chart-reviewer-inner");
  if (inner) inner.style.height = chartHeight + "px";

  if (!display.length) {
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = _chartTextColor();
    ctx.font = "13px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("No members yet", canvas.width / 2, canvas.height / 2);
    return;
  }

  _workloadChart = new Chart(canvas, {
    type: "bar",
    data: {
      labels: display.map((d) => d.name),
      datasets: [
        {
          label: "Active Reviews",
          data: display.map((d) => d.workload),
          backgroundColor: "rgba(20, 184, 166, 0.75)",
          borderColor: "rgba(20, 184, 166, 1)",
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.parsed.x} active review${ctx.parsed.x !== 1 ? "s" : ""}`,
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          ticks: {
            stepSize: 1,
            color: _chartTextColor(),
            font: { size: 11, family: "Inter, sans-serif" },
          },
          grid: { color: _chartGridColor() },
        },
        y: {
          grid: { display: false },
          ticks: { color: _chartTextColor(), font: { size: 12, family: "Inter, sans-serif" } },
        },
      },
    },
  });
}

function _renderTotalPapersChart(data) {
  const canvas = document.getElementById("ld-chart-total-papers");
  if (!canvas) return;

  if (_totalPapersChart) {
    _totalPapersChart.destroy();
    _totalPapersChart = null;
  }

  const BAR_HEIGHT = 36;
  const chartHeight = Math.max(200, data.length * BAR_HEIGHT);
  const inner = canvas.closest(".ld-chart-reviewer-inner");
  if (inner) inner.style.height = chartHeight + "px";

  if (!data.length) {
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = _chartTextColor();
    ctx.font = "13px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("No completed papers yet", canvas.width / 2, canvas.height / 2);
    return;
  }

  // Blue + Orange: safe for all colorblind types (Okabe-Ito / app colorblind palette)
  const COLOR_REVIEW = "rgba(37, 99, 235, 0.8)";
  const COLOR_REVIEW_BORDER = "#2563eb";
  const COLOR_PUBLISHED = "rgba(234, 88, 12, 0.8)";
  const COLOR_PUBLISHED_BORDER = "#ea580c";

  _totalPapersChart = new Chart(canvas, {
    type: "bar",
    data: {
      labels: data.map((d) => d.name),
      datasets: [
        {
          label: "Completed Reviews",
          data: data.map((d) => d.review_done),
          backgroundColor: COLOR_REVIEW,
          borderColor: COLOR_REVIEW_BORDER,
          borderWidth: 1,
          borderRadius: 0,
          stack: "total",
        },
        {
          label: "Published Papers",
          data: data.map((d) => d.published),
          backgroundColor: COLOR_PUBLISHED,
          borderColor: COLOR_PUBLISHED_BORDER,
          borderWidth: 1,
          borderRadius: 4,
          stack: "total",
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          position: "top",
          labels: {
            color: _chartTextColor(),
            font: { size: 12, family: "Inter, sans-serif" },
            padding: 14,
            boxWidth: 12,
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) =>
              ` ${ctx.dataset.label}: ${ctx.parsed.x} paper${ctx.parsed.x !== 1 ? "s" : ""}`,
          },
        },
      },
      scales: {
        x: {
          stacked: true,
          beginAtZero: true,
          ticks: {
            stepSize: 1,
            color: _chartTextColor(),
            font: { size: 11, family: "Inter, sans-serif" },
          },
          grid: { color: _chartGridColor() },
        },
        y: {
          stacked: true,
          grid: { display: false },
          ticks: { color: _chartTextColor(), font: { size: 12, family: "Inter, sans-serif" } },
        },
      },
    },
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

function escapeAttr(s) {
  return String(s ?? "")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}

function navigateToAssignReviewer(paperId) {
  preSelectPaper(paperId);
  navigateToLdSection("assign-reviewer");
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
