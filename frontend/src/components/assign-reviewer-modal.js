// ---------------------------------------------------------------------------
// assign-reviewer-modal.js — Coordinator picks one or more reviewers for a paper
// ---------------------------------------------------------------------------
import {
  createAssignment,
  listAssignableReviewers,
  listLabAssignments,
  listUnassignedPapers,
} from "../services/assignments.js";

function byId(id) {
  return document.getElementById(id);
}

const show = (el) => el?.classList.remove("hidden");
const hide = (el) => el?.classList.add("hidden");

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}

function defaultDeadlineIso() {
  const d = new Date();
  d.setDate(d.getDate() + 14);
  return d.toISOString().slice(0, 10);
}

// Active assignments per reviewer: anything that isn't declined or completed.
function computeWorkloadMap(assignments) {
  const counts = new Map();
  for (const a of assignments || []) {
    const status = a.status || "pending";
    if (status === "declined" || status === "completed") continue;
    counts.set(a.reviewer_id, (counts.get(a.reviewer_id) || 0) + 1);
  }
  return counts;
}

function workloadBadge(count) {
  const cls = count === 0 ? "zero" : count >= 3 ? "heavy" : "";
  const label = count === 1 ? "1 active" : `${count} active`;
  return `<span class="ar-reviewer-workload ${cls}">${escapeHtml(label)}</span>`;
}

function renderReviewerRows(container, reviewers, workload) {
  if (!reviewers.length) {
    container.innerHTML = '<div class="ar-empty">No eligible reviewers in this lab.</div>';
    return;
  }
  container.innerHTML = reviewers
    .map(
      (r) => `
    <label class="ar-reviewer-row">
      <input type="checkbox" name="ar-reviewer" value="${escapeHtml(r.user_id)}" />
      <div class="ar-reviewer-main">
        <span class="ar-reviewer-name">${escapeHtml(r.full_name)}</span>
        <span class="ar-reviewer-email">${escapeHtml(r.email)}</span>
      </div>
      ${workloadBadge(workload.get(r.user_id) || 0)}
    </label>`,
    )
    .join("");
}

function setPaperOptions(select, papers, placeholder) {
  select.innerHTML =
    `<option value="" disabled selected>${placeholder}</option>` +
    papers
      .map(
        (p) =>
          `<option value="${escapeHtml(p.paper_id)}">${escapeHtml(p.title)}</option>`,
      )
      .join("");
}

/**
 * Open the Assign Reviewer modal.
 *
 * @param {object} opts
 * @param {string} [opts.paperId]    Preselect this paper (optional).
 * @param {string} [opts.paperTitle] Shown in header when paperId is given.
 * @param {Array}  [opts.papers]     Precomputed unassigned papers; fetched if omitted.
 * @param {Function} [opts.onAssigned] Called after at least one successful assignment.
 */
export async function openAssignReviewerModal({
  paperId = null,
  paperTitle = null,
  papers = null,
  onAssigned = null,
} = {}) {
  const modal = byId("ar-modal");
  const form = byId("ar-form");
  const paperSelect = byId("ar-paper-select");
  const reviewerList = byId("ar-reviewer-list");
  const deadlineInput = byId("ar-deadline");
  const errorEl = byId("ar-error");
  const submitBtn = byId("ar-submit");
  const titleEl = byId("ar-paper-title");

  if (!modal || !form) {
    console.error("[assign-reviewer-modal] DOM missing");
    return;
  }

  const hideError = () => {
    errorEl.textContent = "";
    hide(errorEl);
  };
  const showError = (msg) => {
    errorEl.textContent = msg;
    show(errorEl);
  };

  hideError();
  deadlineInput.value = defaultDeadlineIso();
  submitBtn.disabled = false;
  submitBtn.textContent = "Assign";

  // --- Load papers ---
  let paperOptions = papers;
  if (!paperOptions) {
    try {
      paperOptions = await listUnassignedPapers();
    } catch (err) {
      console.error("[assign-reviewer-modal] listUnassignedPapers failed:", err);
      paperOptions = [];
    }
  }
  setPaperOptions(paperSelect, paperOptions, "Select a paper");
  if (paperId) {
    paperSelect.value = paperId;
    paperSelect.disabled = true;
  } else {
    paperSelect.disabled = false;
  }

  if (titleEl) {
    titleEl.textContent = paperTitle
      ? `Assigning reviewers for "${paperTitle}".`
      : "Pick one or more reviewers from your lab.";
  }

  // --- Load reviewers + workload in parallel ---
  reviewerList.innerHTML = '<div class="ar-empty">Loading reviewers…</div>';
  const [reviewers, allAssignments] = await Promise.all([
    listAssignableReviewers().catch(() => []),
    listLabAssignments().catch(() => []),
  ]);
  const workload = computeWorkloadMap(allAssignments);
  // Sort lightest-loaded first so the coordinator sees balanced picks on top.
  reviewers.sort(
    (a, b) => (workload.get(a.user_id) || 0) - (workload.get(b.user_id) || 0),
  );
  renderReviewerRows(reviewerList, reviewers, workload);

  // --- Open ---
  show(modal);

  // Close handlers: onclick overwrites, so repeat opens don't stack listeners.
  modal.querySelectorAll("[data-ar-close]").forEach((el) => {
    el.onclick = () => {
      hide(modal);
      paperSelect.disabled = false;
    };
  });

  // Submit handler — using onsubmit overwrites any previous binding.
  form.onsubmit = async (e) => {
    e.preventDefault();
    hideError();

    const selectedPaper = paperSelect.value;
    const selectedReviewerIds = Array.from(
      reviewerList.querySelectorAll('input[name="ar-reviewer"]:checked'),
    ).map((el) => el.value);
    const selectedDeadline = deadlineInput.value;

    if (!selectedPaper) {
      showError("Please select a paper.");
      return;
    }
    if (selectedReviewerIds.length === 0) {
      showError("Please select at least one reviewer.");
      return;
    }

    const deadlineIso = selectedDeadline
      ? new Date(selectedDeadline + "T23:59:59").toISOString()
      : null;

    submitBtn.disabled = true;
    submitBtn.textContent =
      selectedReviewerIds.length > 1 ? "Assigning…" : "Assigning…";

    const failures = [];
    let successes = 0;
    for (const reviewerId of selectedReviewerIds) {
      try {
        await createAssignment({
          paper_id: selectedPaper,
          reviewer_id: reviewerId,
          deadline: deadlineIso,
        });
        successes += 1;
      } catch (err) {
        failures.push({ reviewerId, message: err?.message || "Failed" });
      }
    }

    submitBtn.disabled = false;
    submitBtn.textContent = "Assign";

    if (successes > 0 && onAssigned) {
      try {
        await onAssigned();
      } catch (err) {
        console.error("[assign-reviewer-modal] onAssigned threw:", err);
      }
    }

    if (failures.length === 0) {
      hide(modal);
      paperSelect.disabled = false;
      return;
    }

    const summary =
      successes > 0
        ? `Assigned ${successes} reviewer(s). ${failures.length} failed: ${failures
            .map((f) => f.message)
            .join("; ")}`
        : failures.map((f) => f.message).join("; ");
    showError(summary);
  };
}
