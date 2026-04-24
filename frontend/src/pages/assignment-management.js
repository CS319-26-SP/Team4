// ---------------------------------------------------------------------------
// assignment-management.js — Lab Coordinator: assign reviewers to papers
// ---------------------------------------------------------------------------
import {
  getLabAssignments,
  createAssignment,
  getLabPapers,
  getLabMembers,
  acceptExtension,
  rejectExtension,
  forceAssignReviewer,
} from "../services/lab-api.js";

let pendingPreSelectId = null;

export function preSelectPaper(paperId) {
  pendingPreSelectId = String(paperId);
}

export async function showAssignmentManagement() {
  const section = document.getElementById("ld-section-assign-reviewer");
  if (!section) return;

  section.innerHTML = `
    <h2 class="am-section-title">Assign Reviewer</h2>

    <div class="lm-subsection-header">
      <h3 class="ld-subsection-title">Waiting for Assignment</h3>
    </div>
    <div id="am-unassigned-list" class="am-card-list">
      <div class="am-loading">Loading papers...</div>
    </div>

    <div class="lm-subsection-header" style="margin-top:28px">
      <h3 class="ld-subsection-title">Assigned</h3>
    </div>
    <div id="am-assigned-list" class="am-card-list">
      <div class="am-loading">Loading...</div>
    </div>
  `;

  // Mount modal on document.body so it isn't affected by ancestor transforms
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

  await loadAll();

  if (pendingPreSelectId) {
    const btn = document.querySelector(`.am-assign-btn[data-paper-id="${pendingPreSelectId}"]`);
    if (btn) btn.click();
    pendingPreSelectId = null;
  }
}

let cachedMembers = [];
let cachedPaperAuthorIds = {};

async function loadAll() {
  try {
    const [papers, assignments, membersRes] = await Promise.all([
      getLabPapers().catch(() => []),
      getLabAssignments().catch(() => []),
      getLabMembers().catch(() => ({ members: [] })),
    ]);
    cachedMembers = (membersRes.members || []).filter((m) => !m.is_director);
    cachedPaperAuthorIds = Object.fromEntries(
      papers.map((p) => [String(p.paper_id), (p.author_ids || []).map(String)])
    );

    const activeAssignments = assignments.filter((a) => a.status !== "declined");
    const assignedPaperIds = new Set(activeAssignments.map((a) => String(a.paper_id)));

    // Collect ALL declined assignments, regardless of whether the same paper
    // has other active reviewers. A decline always needs coordinator action.
    const declinedByPaperId = {};
    assignments
      .filter((a) => a.status === "declined")
      .forEach((a) => {
        const pid = String(a.paper_id);
        if (!declinedByPaperId[pid]) declinedByPaperId[pid] = [];
        declinedByPaperId[pid].push(a);
      });

    // "Waiting" section: never-assigned papers + any paper with a declined reviewer
    const unassigned = papers.filter(
      (p) => !assignedPaperIds.has(String(p.paper_id)) || declinedByPaperId[String(p.paper_id)]
    );

    renderUnassigned(unassigned, declinedByPaperId);
    renderAssigned(activeAssignments);
    wireModal();
  } catch {
    document.getElementById("am-unassigned-list").innerHTML = '<div class="am-empty-card">Failed to load data.</div>';
    document.getElementById("am-assigned-list").innerHTML = "";
  }
}

function renderUnassigned(papers, declinedByPaperId = {}) {
  const list = document.getElementById("am-unassigned-list");
  if (!list) return;

  if (!papers.length) {
    list.innerHTML = '<div class="am-empty-card">All papers have been assigned a reviewer.</div>';
    return;
  }

  list.innerHTML = papers.map((p) => {
    const declinedList = declinedByPaperId[String(p.paper_id)] || [];
    const lastDeclined = declinedList[declinedList.length - 1] || null;
    const reviewerName = lastDeclined?.reviewer_name || lastDeclined?.reviewer_email || null;
    const statusClass = lastDeclined ? "declined" : "pending";
    const statusLabel = lastDeclined ? "Declined" : "Waiting";
    const meta = lastDeclined && reviewerName
      ? `Declined by ${esc(reviewerName)}`
      : `Version ${esc(p.version || "v1")} · Submitted ${p.created_at ? new Date(p.created_at).toLocaleDateString() : "—"}`;
    return `
    <div class="am-card">
      <div class="am-card-main">
        <div class="am-card-top">
          <span class="am-card-title">${esc(p.title)}</span>
          <span class="am-status ${statusClass}">${statusLabel}</span>
        </div>
        <div class="am-card-meta">${meta}</div>
      </div>
      <div class="am-card-actions">
        ${lastDeclined ? `<button class="ld-btn secondary am-force-btn" type="button" data-assignment-id="${lastDeclined.assignment_id}" data-reviewer-name="${escAttr(reviewerName || 'this reviewer')}">Force Assign</button>` : ""}
        <button class="ld-btn am-assign-btn" type="button" data-paper-id="${p.paper_id}" data-paper-title="${escAttr(p.title)}">Assign Reviewer</button>
      </div>
    </div>`;
  }).join("");
}

function renderAssigned(assignments) {
  const list = document.getElementById("am-assigned-list");
  if (!list) return;

  if (!assignments.length) {
    list.innerHTML = '<div class="am-empty-card">No assignments yet.</div>';
    return;
  }

  const sorted = [...assignments].sort((a, b) => {
    if (a.status === "extension_requested" && b.status !== "extension_requested") return -1;
    if (b.status === "extension_requested" && a.status !== "extension_requested") return 1;
    return 0;
  });

  list.innerHTML = sorted.map((a) => `
    <div class="am-card" ${a.status === "extension_requested" ? 'style="border-color: #fbbf24;"' : ''}>
      <div class="am-card-main">
        <div class="am-card-top">
          <span class="am-card-title">${esc(a.title)}</span>
          <span class="am-status ${a.status}">${a.status.replace(/_/g, " ")}</span>
        </div>
        <div class="am-card-meta">
          Reviewer: ${esc(a.reviewer_name || a.reviewer_email || "—")} ·
          Deadline: ${a.deadline ? new Date(a.deadline).toLocaleDateString() : "—"} ·
          Assigned ${a.created_at ? new Date(a.created_at).toLocaleDateString() : "—"}
        </div>
        ${a.status === "extension_requested" && a.extension_reason ? `
          <div class="am-card-meta" style="margin-top:4px;font-style:italic;">
            Reason: ${esc(a.extension_reason)} · Requested ${a.extension_days || "?"} day(s)
          </div>` : ""}
      </div>
      ${a.status === "extension_requested" ? `
        <div class="am-card-actions" style="display:flex; gap:8px;">
          <button class="btn btn-sm btn-primary am-ext-accept" data-id="${a.assignment_id}" data-days="${a.extension_days || 7}">Accept</button>
          <button class="btn btn-sm btn-ghost am-ext-reject" data-id="${a.assignment_id}">Reject</button>
        </div>
      ` : ""}
    </div>
  `).join("");

  list.querySelectorAll(".am-ext-accept").forEach((btn) => {
    btn.addEventListener("click", () => {
      showExtModal(btn.dataset.id, "accept", parseInt(btn.dataset.days, 10) || 7);
    });
  });

  list.querySelectorAll(".am-ext-reject").forEach((btn) => {
    btn.addEventListener("click", () => {
      showExtModal(btn.dataset.id, "reject");
    });
  });
}

let extModalConfig = null;

function showExtModal(assignmentId, type, prefillDays = 7) {
  let modal = document.getElementById("am-ext-modal");
  if (!modal) {
    modal = document.createElement("div");
    modal.className = "lm-modal hidden";
    modal.id = "am-ext-modal";
    modal.innerHTML = `
      <div class="lm-modal-backdrop" id="am-ext-backdrop"></div>
      <div class="lm-modal-card">
        <button type="button" class="lm-modal-close" id="am-ext-close">&times;</button>
        <h3 id="am-ext-title"></h3>
        <p class="lm-modal-desc" id="am-ext-desc"></p>
        <div class="form-group" id="am-ext-input-group">
          <label class="am-label">Days</label>
          <input type="number" id="am-ext-days" class="ld-input" value="7" min="1" max="60" />
        </div>
        <div class="am-modal-error hidden" id="am-ext-error"></div>
        <div style="display:flex; justify-content:flex-end; gap:8px; margin-top: 16px;">
          <button type="button" class="btn btn-secondary" id="am-ext-cancel">Cancel</button>
          <button type="button" class="btn btn-primary" id="am-ext-submit">Confirm</button>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    const closeExt = () => {
      modal.classList.add("hidden");
      extModalConfig = null;
    };

    document.getElementById("am-ext-backdrop").addEventListener("click", closeExt);
    document.getElementById("am-ext-close").addEventListener("click", closeExt);
    document.getElementById("am-ext-cancel").addEventListener("click", closeExt);

    document.getElementById("am-ext-submit").addEventListener("click", async () => {
      if (!extModalConfig) return;
      const { id, type } = extModalConfig;
      const errorEl = document.getElementById("am-ext-error");
      const submitBtn = document.getElementById("am-ext-submit");

      errorEl.classList.add("hidden");
      submitBtn.disabled = true;

      try {
        if (type === "accept") {
          const days = document.getElementById("am-ext-days").value;
          if (!days) throw new Error("Please enter a valid number of days.");
          await acceptExtension(id, { days: parseInt(days, 10) });
        } else {
          await rejectExtension(id);
        }
        closeExt();
        await loadAll();
      } catch (err) {
        errorEl.textContent = err.message || "Operation failed.";
        errorEl.classList.remove("hidden");
      } finally {
        submitBtn.disabled = false;
      }
    });
  }

  extModalConfig = { id: assignmentId, type };
  const title = document.getElementById("am-ext-title");
  const desc = document.getElementById("am-ext-desc");
  const inputGrp = document.getElementById("am-ext-input-group");
  const submitBtn = document.getElementById("am-ext-submit");

  document.getElementById("am-ext-error").classList.add("hidden");
  submitBtn.disabled = false;

  if (type === "accept") {
    title.textContent = "Accept Extension";
    desc.textContent = "Confirm the number of days to extend the deadline.";
    inputGrp.classList.remove("hidden");
    document.getElementById("am-ext-days").value = prefillDays;
    submitBtn.textContent = "Accept Extension";
    submitBtn.className = "btn btn-primary";
  } else {
    title.textContent = "Reject Extension";
    desc.textContent = "Are you sure you want to reject this extension request? The deadline will remain unchanged.";
    inputGrp.classList.add("hidden");
    submitBtn.textContent = "Reject Extension";
    submitBtn.className = "btn btn-danger";
  }

  modal.classList.remove("hidden");
}

let selectedPaperId = null;

function wireModal() {
  const modal = document.getElementById("am-modal");
  const closeBtn = document.getElementById("am-modal-close");
  const backdrop = modal?.querySelector(".lm-modal-backdrop");
  const submitBtn = document.getElementById("am-submit-btn");
  const errorEl = document.getElementById("am-modal-error");

  function close() { modal?.classList.add("hidden"); errorEl?.classList.add("hidden"); }
  closeBtn?.addEventListener("click", close);
  backdrop?.addEventListener("click", close);

  document.querySelectorAll(".am-assign-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedPaperId = btn.dataset.paperId;
      const paperName = document.getElementById("am-modal-paper-name");
      if (paperName) paperName.textContent = btn.dataset.paperTitle;
      populateReviewerList();
      modal?.classList.remove("hidden");
    });
  });

  document.querySelectorAll(".am-force-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const name = btn.dataset.reviewerName;
      if (!confirm(`Force-assign this paper back to ${name}? They will receive it as a mandatory review task.`)) return;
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

  submitBtn?.addEventListener("click", async () => {
    errorEl?.classList.add("hidden");
    const checks = document.querySelectorAll(".am-reviewer-check:checked");
    const reviewerIds = Array.from(checks).map((c) => c.value);

    if (!reviewerIds.length) {
      showError(errorEl, "Please select at least one reviewer.");
      return;
    }

    submitBtn.disabled = true;
    const deadlineVal = document.getElementById("am-deadline")?.value;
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

const _WL_MAX = 25;

function _workloadBar(wl = 0) {
  const pct = Math.min(Math.round((wl / _WL_MAX) * 100), 100);
  const color =
    wl >= _WL_MAX ? "#ef4444" :
    wl >= 17      ? "#f97316" :
    wl >= 9       ? "#f59e0b" :
                    "#22c55e";
  return `
    <div style="display:flex;align-items:center;gap:6px;flex:1;min-width:100px;">
      <div style="flex:1;height:6px;background:#e2e8f0;border-radius:3px;overflow:hidden;">
        <div style="width:${pct}%;height:100%;background:${color};border-radius:3px;"></div>
      </div>
      <span style="font-size:0.7rem;color:#64748b;white-space:nowrap;">${wl}/${_WL_MAX}</span>
    </div>`;
}

function populateReviewerList() {
  const container = document.getElementById("am-reviewer-list");
  if (!container) return;
  const authorIds = cachedPaperAuthorIds[String(selectedPaperId)] || [];
  const eligible = cachedMembers.filter((m) => !authorIds.includes(String(m.user_id)));

  if (!eligible.length) {
    container.innerHTML = '<div style="padding:10px;font-size:.84rem;color:#64748b;">No eligible reviewers.</div>';
    return;
  }

  container.innerHTML = eligible.map((m) => `
    <label class="am-reviewer-option">
      <input type="checkbox" class="am-reviewer-check" value="${m.user_id}" />
      <span class="am-reviewer-name">${esc(m.full_name || m.email)}</span>
      ${_workloadBar(m.current_workload ?? 0)}
    </label>
  `).join("");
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
  return String(s ?? "").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}
