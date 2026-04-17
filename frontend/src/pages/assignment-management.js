// ---------------------------------------------------------------------------
// assignment-management.js — Lab Coordinator: assign reviewers to papers
// ---------------------------------------------------------------------------
import {
  getLabAssignments,
  createAssignment,
  getLabPapers,
  getLabMembers,
} from "../services/lab-api.js";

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
      <p class="lm-modal-desc">Select a lab member to review this paper.</p>
      <div class="am-modal-paper" id="am-modal-paper-name"></div>
      <div class="form-group">
        <label class="am-label">Reviewer</label>
        <select id="am-reviewer-select" class="ld-input"></select>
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
}

let cachedMembers = [];

async function loadAll() {
  try {
    const [papers, assignments, membersRes] = await Promise.all([
      getLabPapers().catch(() => []),
      getLabAssignments().catch(() => []),
      getLabMembers().catch(() => ({ members: [] })),
    ]);
    cachedMembers = (membersRes.members || []).filter((m) => !m.is_director);

    // Declined assignments don't count — paper should go back to "Waiting"
    const activeAssignments = assignments.filter((a) => a.status !== "declined");
    const assignedPaperIds = new Set(activeAssignments.map((a) => String(a.paper_id)));
    const unassigned = papers.filter((p) => !assignedPaperIds.has(String(p.paper_id)));

    renderUnassigned(unassigned);
    renderAssigned(activeAssignments);
    wireModal();
  } catch {
    document.getElementById("am-unassigned-list").innerHTML = '<div class="am-empty-card">Failed to load data.</div>';
    document.getElementById("am-assigned-list").innerHTML = "";
  }
}

function renderUnassigned(papers) {
  const list = document.getElementById("am-unassigned-list");
  if (!list) return;

  if (!papers.length) {
    list.innerHTML = '<div class="am-empty-card">All papers have been assigned a reviewer.</div>';
    return;
  }

  list.innerHTML = papers.map((p) => `
    <div class="am-card">
      <div class="am-card-main">
        <div class="am-card-top">
          <span class="am-card-title">${esc(p.title)}</span>
          <span class="am-status pending">Waiting</span>
        </div>
        <div class="am-card-meta">
          Version ${esc(p.version || "v1")} · Submitted ${p.created_at ? new Date(p.created_at).toLocaleDateString() : "—"}
        </div>
      </div>
      <div class="am-card-actions">
        <button class="ld-btn am-assign-btn" type="button" data-paper-id="${p.paper_id}" data-paper-title="${escAttr(p.title)}">Assign Reviewer</button>
      </div>
    </div>
  `).join("");
}

function renderAssigned(assignments) {
  const list = document.getElementById("am-assigned-list");
  if (!list) return;

  if (!assignments.length) {
    list.innerHTML = '<div class="am-empty-card">No assignments yet.</div>';
    return;
  }

  list.innerHTML = assignments.map((a) => `
    <div class="am-card">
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
      </div>
    </div>
  `).join("");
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
      populateReviewerSelect();
      modal?.classList.remove("hidden");
    });
  });

  submitBtn?.addEventListener("click", async () => {
    errorEl?.classList.add("hidden");
    const reviewerId = document.getElementById("am-reviewer-select")?.value;
    const deadlineVal = document.getElementById("am-deadline")?.value;

    if (!reviewerId) {
      showError(errorEl, "Please select a reviewer.");
      return;
    }

    submitBtn.disabled = true;
    try {
      const deadline = deadlineVal ? new Date(deadlineVal).toISOString() : null;
      await createAssignment({ paper_id: selectedPaperId, reviewer_id: reviewerId, deadline });
      close();
      await loadAll();
    } catch (err) {
      showError(errorEl, err.message || "Failed to create assignment.");
    } finally {
      submitBtn.disabled = false;
    }
  });
}

function populateReviewerSelect() {
  const sel = document.getElementById("am-reviewer-select");
  if (!sel) return;
  sel.innerHTML = '<option value="">Select a reviewer</option>' +
    cachedMembers
      .map((m) => `<option value="${m.user_id}">${esc(m.full_name || m.email)}</option>`)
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
  return String(s ?? "").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}
