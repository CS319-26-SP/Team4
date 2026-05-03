// ---------------------------------------------------------------------------
// assignment-management.js — Lab Coordinator: assign reviewers to papers
// ---------------------------------------------------------------------------
import {
  getLabPapers,
  getLabMembers,
  createAssignment,
  acceptExtension,
  rejectExtension,
  forceAssignReviewer,
} from "../services/lab-api.js";
import { updatePaperStatus } from "./papers.js";
import { showPaperDetails } from "./paper-details.js";

let pendingPreSelectId = null;

export function preSelectPaper(paperId) {
  pendingPreSelectId = String(paperId);
}

// ── Status display map ─────────────────────────────────────────────────────
const STATUS_LABEL = {
  awaiting_assignment: "Waiting for Reviewer Assignment",
  pending_acceptance: "Waiting for Response",
  in_review: "In Review",
  review_done: "Complete",
  extension_requested: "Extension Requested",
  declined: "Waiting for Reviewer Assignment",
  accepted: "Accepted",
  rejected: "Rejected",
  published: "Published",
};

const STATUS_CLASS = {
  awaiting_assignment: "waiting",
  pending_acceptance: "pending",
  in_review: "in_progress",
  review_done: "review_done",
  extension_requested: "extension_requested",
  declined: "declined",
  accepted: "accepted",
  rejected: "declined",
  published: "accepted",
};

// Sort options
const SORT_OPTIONS = [
  { value: "ext_first", label: "Extension Requests First" },
  { value: "title_asc", label: "Paper Name (A–Z)" },
  { value: "title_desc", label: "Paper Name (Z–A)" },
  { value: "deadline_asc", label: "Deadline (Earliest First)" },
  { value: "deadline_desc", label: "Deadline (Latest First)" },
  { value: "status", label: "Status" },
  { value: "author", label: "Author" },
];

let currentSort = "ext_first";

// 3-day warning threshold in ms
const THREE_DAYS_MS = 3 * 24 * 60 * 60 * 1000;

// Grid column definition shared between header and rows
const COL_STYLE =
  "grid-template-columns:minmax(0,2fr) minmax(0,1.3fr) minmax(0,1.5fr) 90px 180px 220px";
// Complete rows have an extra "Mark as Published / Mark as Rejected" pair, so
// they need a wider buttons column to avoid overlapping the status tag.
const COL_STYLE_COMPLETE =
  "grid-template-columns:minmax(0,1.6fr) minmax(0,1fr) minmax(0,1.2fr) 70px 110px minmax(380px,auto)";

export async function showAssignmentManagement() {
  const section = document.getElementById("ld-section-assign-reviewer");
  if (!section) return;

  section.innerHTML = `
    <h2 class="am-section-title">Assign Reviewer</h2>

    <div class="lm-subsection-header">
      <h3 class="ld-subsection-title">Waiting for Reviewer Assignment</h3>
    </div>
    <div id="am-unassigned-list" class="am-card-list">
      <div class="am-loading">Loading papers...</div>
    </div>

    <div class="lm-subsection-header" style="margin-top:28px;display:flex;justify-content:space-between;align-items:center;">
      <h3 class="ld-subsection-title" style="margin:0;">Assigned</h3>
      <select id="am-sort-select" class="ld-input" style="width:auto;padding:4px 10px;font-size:.82rem;cursor:pointer;">
        ${SORT_OPTIONS.map((o) => `<option value="${o.value}">${o.label}</option>`).join("")}
      </select>
    </div>
    <div id="am-assigned-list" class="am-assigned-table">
      <div class="am-loading">Loading...</div>
    </div>

    <div class="lm-subsection-header" style="margin-top:28px;">
      <h3 class="ld-subsection-title">Complete</h3>
    </div>
    <div id="am-complete-list" class="am-card-list">
      <div class="am-loading">Loading...</div>
    </div>
  `;

  // Assign reviewer modal (body-mounted)
  let modal = document.getElementById("am-modal");
  if (modal) modal.remove();
  modal = document.createElement("div");
  modal.className = "lm-modal hidden";
  modal.id = "am-modal";
  modal.innerHTML = `
    <div class="lm-modal-backdrop"></div>
    <div class="lm-modal-card">
      <button type="button" class="lm-modal-close" id="am-modal-close">&times;</button>
      <h3>Assign Reviewer</h3>
      <p class="lm-modal-desc">Select one or more lab members to review this paper.</p>
      <div class="am-modal-paper" id="am-modal-paper-name"></div>
      <div class="form-group">
        <label class="am-label">Reviewers</label>
        <div class="am-reviewer-list" id="am-reviewer-list"></div>
      </div>
      <div class="form-group">
        <label class="am-label">Deadline (optional)</label>
        <input type="date" id="am-deadline" class="ld-input" />
      </div>
      <div class="am-modal-error hidden" id="am-modal-error"></div>
      <button type="button" class="btn btn-primary lm-modal-submit" id="am-submit-btn">Assign</button>
    </div>
  `;
  document.body.appendChild(modal);

  document.getElementById("am-sort-select")?.addEventListener("change", (e) => {
    currentSort = e.target.value;
    if (cachedAssigned.length) renderAssigned(cachedAssigned);
  });

  // Wire modal close/submit handlers once per page show. Row-level assign
  // buttons are re-bound on every loadAll() since their DOM is recreated.
  wireAssignModalOnce();

  await loadAll();

  if (pendingPreSelectId) {
    const btn = document.querySelector(`.am-assign-btn[data-paper-id="${pendingPreSelectId}"]`);
    if (btn) btn.click();
    pendingPreSelectId = null;
  }
}

let cachedMembers = [];
let cachedPaperAuthorIds = {}; // paper_id → Set<user_id string> of all authors
let cachedAssigned = [];

async function loadAll() {
  try {
    const [papers, membersRes] = await Promise.all([
      getLabPapers().catch(() => []),
      getLabMembers().catch(() => ({ members: [] })),
    ]);
    cachedMembers = (membersRes.members || []).filter(
      (m) => !m.is_director && m.member_type !== "guest"
    );

    // Cache all author_ids per paper so every author is excluded from reviewer list
    cachedPaperAuthorIds = Object.fromEntries(
      papers.map((p) => [String(p.paper_id), new Set((p.author_ids || []).map(String))])
    );

    const unassigned = papers.filter(
      (p) => p.display_status === "awaiting_assignment" || p.display_status === "declined"
    );
    const complete = papers.filter((p) => p.display_status === "review_done");
    cachedAssigned = papers.filter(
      (p) =>
        p.display_status !== "awaiting_assignment" &&
        p.display_status !== "declined" &&
        p.display_status !== "review_done" &&
        p.display_status !== "accepted" &&
        p.display_status !== "rejected" &&
        p.display_status !== "published"
    );

    renderUnassigned(unassigned);
    renderAssigned(cachedAssigned);
    renderComplete(complete);
    // Re-attach click listeners to the row-level "Assign Reviewer" buttons
    // (their DOM nodes were just replaced by innerHTML). Modal close/submit
    // handlers are wired once in showAssignmentManagement to avoid stacking
    // and to keep the button's disabled state in sync.
    wireAssignButtons();
  } catch {
    document.getElementById("am-unassigned-list").innerHTML =
      '<div class="am-empty-card">Failed to load data.</div>';
    document.getElementById("am-assigned-list").innerHTML = "";
  }
}

// ── Unassigned / declined papers ───────────────────────────────────────────
function renderUnassigned(papers) {
  const list = document.getElementById("am-unassigned-list");
  if (!list) return;

  if (!papers.length) {
    list.innerHTML = '<div class="am-empty-card">All papers have been assigned a reviewer.</div>';
    return;
  }

  list.innerHTML = papers
    .map((p) => {
      const isDeclined = p.display_status === "declined";
      const submittedStr = p.created_at ? new Date(p.created_at).toLocaleDateString() : "—";
      const metaText =
        isDeclined && p.decline_info
          ? `Declined by ${esc(p.decline_info)}`
          : `Submitted ${submittedStr}`;
      return `
    <div class="am-row">
      <div class="am-row-inner" style="${COL_STYLE}">
        <span class="am-row-cell title" title="${escAttr(p.title)}">${esc(p.title)}</span>
        <span class="am-row-cell muted" title="${escAttr(p.author_name || "")}">${p.author_name ? esc(p.author_name) : "—"}</span>
        <span class="am-row-cell muted">—</span>
        <span class="am-row-cell muted">—</span>
        <span class="am-row-cell"><span class="am-status ${isDeclined ? "declined" : "waiting"}">${isDeclined ? "Declined" : "Waiting"}</span></span>
        <div class="am-row-btns">
          ${isDeclined ? `<button class="btn btn-chip btn-chip-orange am-force-btn" type="button" data-assignment-id="${p.assignment_id}" data-reviewer-name="${escAttr(p.decline_info || "this reviewer")}">Force Assign</button>` : ""}
          <button class="btn btn-chip btn-chip-purple am-assign-btn" type="button" data-paper-id="${p.paper_id}" data-paper-title="${escAttr(p.title)}">Assign Reviewer</button>
          ${p.overleaf_link ? `<a href="${escAttr(p.overleaf_link)}" target="_blank" rel="noopener" class="btn btn-chip btn-chip-teal">Overleaf ↗</a>` : ""}
        </div>
      </div>
    </div>`;
    })
    .join("");

  list.querySelectorAll(".am-force-btn").forEach((btn) => {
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
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to force assign.");
        btn.disabled = false;
      }
    });
  });
}

// ── Complete papers (all reviews done — coordinator decides outcome) ──────
function renderComplete(papers) {
  const list = document.getElementById("am-complete-list");
  if (!list) return;

  if (!papers.length) {
    list.innerHTML = '<div class="am-empty-card">No completed reviews awaiting a decision.</div>';
    return;
  }

  list.innerHTML = papers
    .map((p) => {
      const reviewerNames = (p.reviewers || [])
        .filter((r) => r.status === "review_done")
        .map((r) => esc(r.reviewer_name || "—"))
        .join(", ");
      return `
    <div class="am-row">
      <div class="am-row-inner" style="${COL_STYLE_COMPLETE}">
        <span class="am-row-cell title" title="${escAttr(p.title)}">${esc(p.title)}</span>
        <span class="am-row-cell muted" title="${escAttr(p.author_name || "")}">${p.author_name ? esc(p.author_name) : "—"}</span>
        <span class="am-row-cell muted">${reviewerNames || "—"}</span>
        <span class="am-row-cell muted">—</span>
        <span class="am-row-cell"><span class="am-status review_done">Complete</span></span>
        <div class="am-row-btns">
          ${p.overleaf_link ? `<a href="${escAttr(p.overleaf_link)}" target="_blank" rel="noopener" class="btn btn-chip btn-chip-teal">Overleaf ↗</a>` : ""}
          <button class="btn btn-chip am-view-btn" data-paper-id="${p.paper_id}">View</button>
          <button class="btn btn-chip btn-chip-green am-mark-published" data-paper-id="${p.paper_id}">Mark as Published</button>
          <button class="btn btn-chip btn-chip-red am-mark-rejected" data-paper-id="${p.paper_id}">Mark as Rejected</button>
        </div>
      </div>
    </div>`;
    })
    .join("");

  list.querySelectorAll(".am-view-btn").forEach((btn) => {
    btn.addEventListener("click", () => showPaperDetails(btn.dataset.paperId));
  });

  list.querySelectorAll(".am-mark-published").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Mark this paper as Published?")) return;
      btn.disabled = true;
      try {
        await updatePaperStatus(btn.dataset.paperId, "published");
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to mark as published.");
        btn.disabled = false;
      }
    });
  });

  list.querySelectorAll(".am-mark-rejected").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (
        !confirm(
          "Mark this paper as Rejected? The author will be able to resubmit it to a different venue."
        )
      )
        return;
      btn.disabled = true;
      try {
        await updatePaperStatus(btn.dataset.paperId, "rejected");
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to mark as rejected.");
        btn.disabled = false;
      }
    });
  });
}

// ── Assigned papers ────────────────────────────────────────────────────────
// Parse only the YYYY-MM-DD part of an ISO string and build a LOCAL date,
// avoiding UTC→local timezone day-shift (e.g. 23:59:59 UTC = next day in UTC+3).
function _dateFromIso(iso) {
  const [y, m, d] = String(iso).split("T")[0].split("-").map(Number);
  return new Date(y, m - 1, d);
}

function _computeRequestedDate(deadline, extensionDays) {
  if (!deadline || !extensionDays) return null;
  const base = _dateFromIso(deadline);
  base.setDate(base.getDate() + extensionDays);
  return base;
}

function _deadlineBadge(deadline) {
  if (!deadline) return "—";
  const dl = _dateFromIso(deadline);
  const remaining = dl - Date.now();
  const dateStr = dl.toLocaleDateString();
  if (remaining > 0 && remaining <= THREE_DAYS_MS) {
    return `<span style="color:#dc2626;font-weight:600;" title="Due soon">⚠ ${dateStr}</span>`;
  }
  return dateStr;
}

function _sortPapers(papers) {
  const copy = [...papers];
  const dl = (p) => {
    const dates = (p.reviewers || [])
      .filter((r) => r.status !== "declined" && r.deadline)
      .map((r) => new Date(r.deadline).getTime());
    return dates.length ? Math.min(...dates) : Infinity;
  };
  switch (currentSort) {
    case "title_asc":
      return copy.sort((a, b) => (a.title || "").localeCompare(b.title || ""));
    case "title_desc":
      return copy.sort((a, b) => (b.title || "").localeCompare(a.title || ""));
    case "deadline_asc":
      return copy.sort((a, b) => dl(a) - dl(b));
    case "deadline_desc":
      return copy.sort((a, b) => dl(b) - dl(a));
    case "status": {
      const order = [
        "extension_requested",
        "pending_acceptance",
        "in_review",
        "review_done",
        "accepted",
        "rejected",
      ];
      return copy.sort((a, b) => {
        const ia = order.indexOf(a.display_status);
        const ib = order.indexOf(b.display_status);
        return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
      });
    }
    case "author":
      return copy.sort((a, b) => (a.author_name || "").localeCompare(b.author_name || ""));
    default: // ext_first
      return copy.sort((a, b) => {
        const ae = a.display_status === "extension_requested";
        const be = b.display_status === "extension_requested";
        return ae === be ? 0 : ae ? -1 : 1;
      });
  }
}

// Build the extension-request action block for a single reviewer assignment
function _buildExtRow(assignmentId, reviewerName, deadline, extensionDays, extensionReason, today) {
  const reqDate = _computeRequestedDate(deadline, extensionDays);
  const reqDateISO = reqDate
    ? `${reqDate.getFullYear()}-${String(reqDate.getMonth() + 1).padStart(2, "0")}-${String(reqDate.getDate()).padStart(2, "0")}`
    : "";
  const reqDateStr = reqDate ? reqDate.toLocaleDateString() : "—";
  return `
    <div class="am-ext-reviewer-row">
      <div style="font-size:.82rem;color:var(--text-secondary);margin-bottom:8px;">
        <strong>${esc(reviewerName || "Reviewer")}</strong> requested extension until
        <strong>${reqDateStr}</strong>${extensionReason ? ` · "${esc(extensionReason)}"` : ""}
      </div>
      <div style="display:flex;align-items:flex-start;gap:12px;flex-wrap:wrap;">
        <div>
          <div style="font-size:.74rem;color:var(--text-secondary);margin-bottom:5px;">Accept with date:</div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <button class="btn btn-chip btn-chip-green am-ext-accept-requested" data-id="${assignmentId}" data-date="${reqDateISO}">
              Accept requested (${reqDateStr})
            </button>
            <span style="font-size:.78rem;color:var(--text-secondary);">or</span>
            <input type="date" class="ld-input am-ext-custom-date" value="${reqDateISO}" min="${today}" style="padding:3px 8px;font-size:.78rem;height:30px;width:140px;" />
            <button class="btn btn-chip am-ext-accept-custom" data-id="${assignmentId}">Accept custom date</button>
          </div>
        </div>
        <div style="flex:1;min-width:180px;">
          <div style="font-size:.74rem;color:var(--text-secondary);margin-bottom:5px;">Note (optional):</div>
          <input type="text" class="ld-input am-ext-note" placeholder="Add a note to the reviewer..." style="width:100%;padding:3px 8px;font-size:.78rem;height:30px;" />
        </div>
        <button class="btn btn-chip btn-chip-red am-ext-reject" data-id="${assignmentId}" style="align-self:flex-end;">Reject</button>
      </div>
    </div>`;
}

function renderAssigned(papers) {
  const list = document.getElementById("am-assigned-list");
  if (!list) return;

  if (!papers.length) {
    list.innerHTML = '<div class="am-empty-card">No assignments yet.</div>';
    return;
  }

  const sortEl = document.getElementById("am-sort-select");
  if (sortEl) sortEl.value = currentSort;

  const sorted = _sortPapers(papers);
  const _now = new Date();
  const today = `${_now.getFullYear()}-${String(_now.getMonth() + 1).padStart(2, "0")}-${String(_now.getDate()).padStart(2, "0")}`;

  const items = sorted
    .map((p) => {
      const hasExt = p.display_status === "extension_requested";
      const statusLabel = STATUS_LABEL[p.display_status] || p.display_status.replace(/_/g, " ");
      const statusCls = STATUS_CLASS[p.display_status] || "pending";

      const allReviewers = p.reviewers || [];
      const activeReviewers = allReviewers.filter((r) => r.status !== "declined");
      const activeCount = activeReviewers.length;

      const deadlines = activeReviewers.map((r) => r.deadline).filter(Boolean);
      const earliestDeadline = deadlines.length
        ? deadlines.reduce((a, b) => (new Date(a) < new Date(b) ? a : b))
        : null;

      const uid = String(p.paper_id).replace(/-/g, "").slice(0, 10);

      const extCount = allReviewers.filter((r) => r.status === "extension_requested").length;
      const declineCount = allReviewers.filter((r) => r.status === "declined").length;
      const hasDecline = declineCount > 0;
      const updateBadges = [
        extCount > 0
          ? `<span class="am-update-badge am-update-badge-ext">⚠ Extension Request${extCount > 1 ? "s (" + extCount + ")" : ""}</span>`
          : "",
        declineCount > 0
          ? `<span class="am-update-badge am-update-badge-declined">⚠ Declined${declineCount > 1 ? " (" + declineCount + ")" : ""}</span>`
          : "",
      ].join("");

      // Build per-reviewer sub-rows
      const reviewerRows = allReviewers
        .map((r) => {
          const isDeclined = r.status === "declined";
          const isExt = r.status === "extension_requested";
          const rStatusCls =
            r.status === "declined"
              ? "declined"
              : r.status === "extension_requested"
                ? "extension_requested"
                : r.status === "review_done"
                  ? "review_done"
                  : r.status === "pending_acceptance"
                    ? "pending"
                    : "in_progress";
          const rStatusLabel = r.status.replace(/_/g, " ");
          const extHtml = isExt
            ? `<div class="am-row-ext-block" style="margin-top:6px;">${_buildExtRow(r.assignment_id, r.reviewer_name, r.deadline, r.extension_days, r.extension_reason, today)}</div>`
            : "";
          const forceBadge = r.is_force_assigned
            ? `<span style="font-size:.7rem;background:#ffedd5;color:#9a3412;padding:1px 7px;border-radius:9999px;font-weight:600;">Force Assigned</span>`
            : "";
          const declineBlock = isDeclined
            ? `
        <div class="am-decline-info">
          ${r.decline_reason ? `<span class="am-decline-label">Reason:</span> ${esc(r.decline_reason)}` : ""}
          ${r.decline_comments ? `<span class="am-decline-label" style="margin-left:10px;">Comments:</span> ${esc(r.decline_comments)}` : ""}
          <button class="btn btn-chip btn-chip-orange am-force-assign-btn" data-id="${r.assignment_id}" style="margin-left:12px;font-size:.72rem;padding:2px 10px;">Force Assign</button>
        </div>`
            : "";
          return `
        <div class="am-reviewer-sub-row ${isExt ? "am-reviewer-sub-ext" : ""} ${isDeclined ? "am-reviewer-sub-declined" : ""}">
          <div class="am-reviewer-sub-header">
            <span class="am-reviewer-sub-name">${esc(r.reviewer_name || "—")}</span>
            <span style="font-size:.78rem;color:var(--text-secondary);">${r.deadline ? _deadlineBadge(r.deadline) : "—"}</span>
            <span class="am-status ${rStatusCls}" style="font-size:.7rem;">${rStatusLabel}</span>
            ${forceBadge}
          </div>
          ${declineBlock}
          ${extHtml}
        </div>`;
        })
        .join("");

      // Fallback extension block if no reviewer-level status matched
      let fallbackExtBlock = "";
      if (
        !allReviewers.some((r) => r.status === "extension_requested") &&
        hasExt &&
        p.assignment_id
      ) {
        fallbackExtBlock = `<div class="am-row-ext-block" style="margin-top:6px;">${_buildExtRow(p.assignment_id, p.reviewer_name, earliestDeadline, p.extension_days, p.extension_reason, today)}</div>`;
      }

      return `
      <div class="am-paper-item ${hasExt ? "am-paper-item-ext" : ""} ${hasDecline ? "am-paper-item-declined" : ""}" id="am-paper-${uid}">
        <div class="am-paper-header">
          <span class="am-paper-toggle" data-uid="${uid}">▶</span>
          <span class="am-row-cell title" style="flex:1;min-width:0;" title="${escAttr(p.title)}">${esc(p.title)}</span>
          ${updateBadges}
          <span class="am-row-cell muted" style="flex:0 0 auto;max-width:160px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escAttr(p.author_name || "")}">${p.author_name ? esc(p.author_name) : "—"}</span>
          <span style="font-size:.76rem;color:var(--text-secondary);white-space:nowrap;flex-shrink:0;">${activeCount} reviewer${activeCount !== 1 ? "s" : ""}</span>
          <span style="font-size:.78rem;flex-shrink:0;">${_deadlineBadge(earliestDeadline)}</span>
          <span class="am-status ${statusCls}" style="white-space:nowrap;flex-shrink:0;">${statusLabel}</span>
          <div class="am-row-btns" style="flex-shrink:0;">
            ${p.overleaf_link ? `<a href="${escAttr(p.overleaf_link)}" target="_blank" rel="noopener" class="btn btn-chip btn-chip-teal">Overleaf ↗</a>` : ""}
            <button class="btn btn-chip am-view-btn" data-paper-id="${p.paper_id}">View</button>
            <button class="btn btn-chip btn-chip-purple am-assign-btn" data-paper-id="${p.paper_id}" data-paper-title="${escAttr(p.title)}">+ Reviewer</button>
          </div>
        </div>
        <div class="am-paper-detail hidden" id="am-detail-${uid}">
          ${
            allReviewers.length
              ? reviewerRows + fallbackExtBlock
              : '<div style="padding:8px 0;font-size:.82rem;color:var(--text-secondary);">No reviewers assigned yet.</div>'
          }
        </div>
      </div>`;
    })
    .join("");

  list.innerHTML = items;

  // Toggle expand/collapse on header click
  list.querySelectorAll(".am-paper-toggle").forEach((toggle) => {
    toggle.addEventListener("click", (e) => {
      e.stopPropagation();
      const uid = toggle.dataset.uid;
      const detail = document.getElementById(`am-detail-${uid}`);
      const isOpen = !detail.classList.contains("hidden");
      detail.classList.toggle("hidden", isOpen);
      toggle.textContent = isOpen ? "▶" : "▼";
    });
  });

  // Also toggle when clicking the header row itself (not buttons)
  list.querySelectorAll(".am-paper-header").forEach((header) => {
    header.addEventListener("click", (e) => {
      if (e.target.closest("button, a, input")) return;
      header.querySelector(".am-paper-toggle")?.click();
    });
  });

  // Auto-expand papers with extension requests or declined reviewers
  list.querySelectorAll(".am-paper-item-ext, .am-paper-item-declined").forEach((item) => {
    const uid = item.id.replace("am-paper-", "");
    const detail = document.getElementById(`am-detail-${uid}`);
    if (detail) {
      detail.classList.remove("hidden");
      item.querySelector(".am-paper-toggle").textContent = "▼";
    }
  });

  list.querySelectorAll(".am-view-btn").forEach((btn) => {
    btn.addEventListener("click", () => showPaperDetails(btn.dataset.paperId));
  });

  list.querySelectorAll(".am-ext-accept-requested").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const new_deadline = btn.dataset.date;
      if (!new_deadline) return;
      const note =
        btn.closest(".am-ext-reviewer-row")?.querySelector(".am-ext-note")?.value?.trim() ||
        undefined;
      btn.disabled = true;
      try {
        await acceptExtension(btn.dataset.id, { new_deadline, ...(note ? { note } : {}) });
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to accept extension.");
        btn.disabled = false;
      }
    });
  });

  list.querySelectorAll(".am-ext-accept-custom").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const row = btn.closest(".am-ext-reviewer-row");
      const new_deadline = row?.querySelector(".am-ext-custom-date")?.value;
      if (!new_deadline) {
        row?.querySelector(".am-ext-custom-date")?.focus();
        return;
      }
      const note = row?.querySelector(".am-ext-note")?.value?.trim() || undefined;
      btn.disabled = true;
      try {
        await acceptExtension(btn.dataset.id, { new_deadline, ...(note ? { note } : {}) });
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to accept extension.");
        btn.disabled = false;
      }
    });
  });

  list.querySelectorAll(".am-ext-reject").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (
        !confirm(
          "Reject this extension request? The deadline will remain unchanged and no further extensions can be requested."
        )
      )
        return;
      btn.disabled = true;
      try {
        await rejectExtension(btn.dataset.id);
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to reject extension.");
        btn.disabled = false;
      }
    });
  });

  list.querySelectorAll(".am-force-assign-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Force-assign this reviewer? They will not be able to decline again.")) return;
      btn.disabled = true;
      try {
        await forceAssignReviewer(btn.dataset.id);
        await loadAll();
      } catch (err) {
        alert(err.message || "Failed to force assign.");
        btn.disabled = false;
      }
    });
  });
}

// ── Assign reviewer modal ──────────────────────────────────────────────────
let selectedPaperId = null;

// Wired once per page show. The modal lives in document.body and outlives
// loadAll() rerenders, so its close/submit handlers must not be re-attached
// on each loadAll — doing so stacked listeners and fired N parallel
// createAssignment requests on a single click.
function wireAssignModalOnce() {
  const modal = document.getElementById("am-modal");
  const closeBtn = document.getElementById("am-modal-close");
  const submitBtn = document.getElementById("am-submit-btn");
  const backdrop = modal?.querySelector(".lm-modal-backdrop");
  const errorEl = document.getElementById("am-modal-error");

  function close() {
    modal?.classList.add("hidden");
    errorEl?.classList.add("hidden");
  }
  closeBtn?.addEventListener("click", close);
  backdrop?.addEventListener("click", close);

  submitBtn?.addEventListener("click", async () => {
    errorEl?.classList.add("hidden");
    const checks = document.querySelectorAll(".am-reviewer-check:checked");
    const reviewerIds = Array.from(checks).map((c) => c.value);

    if (!reviewerIds.length) {
      showError(errorEl, "Please select at least one reviewer.");
      return;
    }

    const deadlineVal = document.getElementById("am-deadline")?.value;
    if (deadlineVal) {
      const [dy, dm, dd] = deadlineVal.split("-").map(Number);
      const chosen = new Date(dy, dm - 1, dd);
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      if (chosen < today) {
        showError(errorEl, "Deadline cannot be in the past.");
        return;
      }
    }

    submitBtn.disabled = true;
    const deadline = deadlineVal ? new Date(deadlineVal).toISOString() : null;

    try {
      for (const reviewerId of reviewerIds) {
        await createAssignment({ paper_id: selectedPaperId, reviewer_id: reviewerId, deadline });
      }
      close();
      await loadAll();
    } catch (err) {
      showError(errorEl, err.message || "Failed to create assignment.");
    } finally {
      submitBtn.disabled = false;
    }
  });
}

// Re-bound on every loadAll() because the row DOM is recreated by innerHTML.
function wireAssignButtons() {
  const modal = document.getElementById("am-modal");
  document.querySelectorAll(".am-assign-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedPaperId = btn.dataset.paperId;
      const paperName = document.getElementById("am-modal-paper-name");
      if (paperName) paperName.textContent = btn.dataset.paperTitle;
      const deadlineInput = document.getElementById("am-deadline");
      if (deadlineInput) {
        deadlineInput.min = new Date().toISOString().split("T")[0];
        deadlineInput.value = "";
      }
      populateReviewerList();
      modal?.classList.remove("hidden");
    });
  });
}

function _workloadLabel(wl = 0) {
  return `<span style="font-size:0.75rem;color:#64748b;white-space:nowrap;">working on ${wl} paper${wl !== 1 ? "s" : ""}</span>`;
}

function populateReviewerList() {
  const container = document.getElementById("am-reviewer-list");
  if (!container) return;
  const authorIds = cachedPaperAuthorIds[String(selectedPaperId)] || new Set();
  // Exclude all authors of the paper — they cannot review their own paper
  const eligible = cachedMembers.filter((m) => !authorIds.has(String(m.user_id)));

  if (!eligible.length) {
    container.innerHTML =
      '<div style="padding:10px;font-size:.84rem;color:#64748b;">No eligible reviewers.</div>';
    return;
  }

  const sorted = [...eligible].sort(
    (a, b) => (a.current_workload ?? 0) - (b.current_workload ?? 0)
  );

  container.innerHTML = sorted
    .map(
      (m) => `
    <label class="am-reviewer-option">
      <input type="checkbox" class="am-reviewer-check" value="${m.user_id}" />
      <span class="am-reviewer-name">${esc(m.full_name || m.email)}</span>
      ${_workloadLabel(m.current_workload ?? 0)}
    </label>
  `
    )
    .join("");
}

function showError(el, msg) {
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

function escAttr(s) {
  return String(s ?? "")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}
