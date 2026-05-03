// ---------------------------------------------------------------------------
// my-reviews.js — Reviewer: view assignments, accept/decline, submit review
// ---------------------------------------------------------------------------
import {
  getMyAssignments,
  acceptAssignment,
  declineAssignment,
  requestExtension,
  submitReview,
} from "../services/lab-api.js";
import { showPaperDetails } from "./paper-details.js";

export async function showMyReviews() {
  const section = document.getElementById("section-my-reviews");
  if (!section) return;

  section.innerHTML = `
    <h2 class="mr-title">My Reviews</h2>
    <div id="mr-list" class="mr-list"><div class="mr-loading">Loading assignments...</div></div>

    <!-- Decline modal -->
    <div class="lm-modal hidden" id="mr-decline-modal">
      <div class="lm-modal-backdrop"></div>
      <div class="lm-modal-card">
        <button type="button" class="lm-modal-close" id="mr-decline-close">&times;</button>
        <h3>Decline Assignment</h3>
        <div class="form-group">
          <label class="am-label">Reason</label>
          <select id="mr-decline-reason" class="ld-input">
            <option value="conflict_of_interest">Conflict of Interest</option>
            <option value="workload">Too Much Workload</option>
            <option value="out_of_expertise">Out of My Expertise</option>
            <option value="other">Other</option>
          </select>
        </div>
        <div class="form-group">
          <label class="am-label">Comments</label>
          <textarea id="mr-decline-comments" class="ld-input" rows="3" placeholder="Explain your reason..."></textarea>
        </div>
        <div class="am-modal-error hidden" id="mr-decline-error"></div>
        <button type="button" class="btn btn-primary lm-modal-submit" id="mr-decline-submit">Decline</button>
      </div>
    </div>

    <!-- Extension modal -->
    <div class="lm-modal hidden" id="mr-ext-modal">
      <div class="lm-modal-backdrop"></div>
      <div class="lm-modal-card">
        <button type="button" class="lm-modal-close" id="mr-ext-close">&times;</button>
        <h3>Request Extension</h3>
        <p class="lm-modal-desc" id="mr-ext-current-dl"></p>
        <div class="form-group">
          <label class="am-label">Requested New Deadline</label>
          <input type="date" id="mr-ext-new-deadline" class="ld-input" />
        </div>
        <div class="form-group">
          <label class="am-label">Reason</label>
          <textarea id="mr-ext-reason" class="ld-input" rows="3" placeholder="Why do you need more time?"></textarea>
        </div>
        <div class="am-modal-error hidden" id="mr-ext-error"></div>
        <button type="button" class="btn btn-primary lm-modal-submit" id="mr-ext-submit">Request</button>
      </div>
    </div>

    <!-- Review submit confirmation modal -->
    <div class="lm-modal hidden" id="mr-review-modal">
      <div class="lm-modal-backdrop"></div>
      <div class="lm-modal-card" style="max-width:380px;">
        <button type="button" class="lm-modal-close" id="mr-review-close">&times;</button>
        <h3>Submit Review</h3>
        <p style="color:var(--text-secondary);font-size:.9rem;margin:8px 0 16px;">Are you sure you want to submit this review? This action cannot be undone.</p>
        <div class="am-modal-error hidden" id="mr-review-error"></div>
        <div style="display:flex;gap:10px;justify-content:flex-end;">
          <button type="button" class="btn btn-secondary" id="mr-review-cancel">Cancel</button>
          <button type="button" class="btn btn-primary" id="mr-review-submit">Yes, Submit</button>
        </div>
      </div>
    </div>
  `;

  await loadMyAssignments();
}

let currentAssignmentId = null;
let currentExtensionDeadline = null;

async function loadMyAssignments() {
  const list = document.getElementById("mr-list");
  if (!list) return;

  try {
    const assignments = await getMyAssignments();
    if (!assignments.length) {
      list.innerHTML = '<div class="mr-empty">No review assignments yet.</div>';
      return;
    }

    list.innerHTML = assignments
      .map((a) => {
        const deadline = a.deadline ? new Date(a.deadline).toLocaleDateString() : "No deadline";
        const actions = buildActions(a);

        // Extra badges for pending state
        let extraBadges = "";
        if (a.status === "pending") {
          if (a.is_force_assigned) {
            extraBadges += `<span class="mr-force-badge">Force Assigned</span>`;
          }
          if (a.extension_requested) {
            extraBadges += `<span class="mr-ext-pending-badge">Extension pending review</span>`;
          } else if (a.extension_approved === false) {
            extraBadges += `<span class="mr-ext-denied-badge">Extension denied</span>`;
          }
        }

        return `
        <div class="mr-card" data-id="${a.assignment_id}">
          <div class="mr-card-top">
            <div class="mr-card-info">
              <span class="mr-card-title">${esc(a.title)}</span>
              <span class="mr-card-meta">Version ${esc(a.version)} &middot; Deadline: ${deadline}</span>
            </div>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end;">
              ${extraBadges}
              <span class="am-status ${a.status}">${a.status.replace(/_/g, " ")}</span>
            </div>
          </div>
          <div class="mr-card-actions">
            <button class="btn btn-ghost btn-sm mr-view-paper" data-paper-id="${a.paper_id}">View Paper</button>
            ${actions}
          </div>
        </div>`;
      })
      .join("");

    wireCardActions(assignments);
  } catch {
    list.innerHTML = '<div class="mr-empty">Failed to load assignments.</div>';
  }
}

function buildActions(a) {
  if (a.status === "pending") {
    const isForceAssigned = !!a.is_force_assigned;
    const extensionRejected = a.extension_approved === false && !a.extension_requested;
    const extensionPending = !!a.extension_requested;

    const declineBtn = isForceAssigned
      ? ""
      : `
      <button class="btn btn-secondary btn-sm mr-decline" data-id="${a.assignment_id}">Decline</button>`;

    let extensionSection = "";
    if (extensionRejected) {
      extensionSection = `<span class="mr-ext-denied-inline">Extension denied — original deadline applies. No further extension can be requested.</span>`;
    } else if (extensionPending) {
      extensionSection = `
        <button class="btn btn-ghost btn-sm mr-extension"
          data-id="${a.assignment_id}"
          data-deadline="${a.deadline || ""}"
          data-pending="1"
          data-ext-reason="${(a.extension_reason || "").replace(/"/g, "&quot;")}"
          data-ext-days="${a.extension_days || ""}">Edit Extension Request</button>`;
    } else {
      extensionSection = `
        <button class="btn btn-ghost btn-sm mr-extension"
          data-id="${a.assignment_id}"
          data-deadline="${a.deadline || ""}"
          data-pending="0"
          data-ext-reason=""
          data-ext-days="">Request Extension</button>`;
    }

    return `
      <button class="btn btn-primary btn-sm mr-accept" data-id="${a.assignment_id}">Accept</button>
      ${declineBtn}
      ${extensionSection}`;
  }

  if (a.status === "extension_requested" || a.status === "in_progress") {
    let extensionBanner = "";
    if (a.extension_approved === true) {
      extensionBanner = `<div class="mr-ext-banner accepted">Extension accepted — new deadline applies.</div>`;
    }

    return `
      ${extensionBanner}
      <div class="mr-review-form" data-id="${a.assignment_id}">
        <div class="mr-review-fields">
          <select class="ld-input mr-score-select" style="width:auto;">
            <option value="1">Score: 1 - Poor</option>
            <option value="2">Score: 2 - Below Average</option>
            <option value="3" selected>Score: 3 - Average</option>
            <option value="4">Score: 4 - Good</option>
            <option value="5">Score: 5 - Excellent</option>
          </select>
          <select class="ld-input mr-rec-select" style="width:auto;">
            <option value="accept">Accept</option>
            <option value="revision">Needs Revision</option>
            <option value="reject">Reject</option>
          </select>
        </div>
        <textarea class="ld-input mr-comments-area" rows="2" placeholder="Comments (optional)..." style="margin-top:8px;width:100%;box-sizing:border-box;"></textarea>
        <div class="mr-card-actions" style="margin-top:8px;">
          <button class="btn btn-primary btn-sm mr-submit-review" data-id="${a.assignment_id}">Submit Review</button>
        </div>
      </div>`;
  }

  return "";
}

function wireCardActions(assignments) {
  // View Paper
  document.querySelectorAll(".mr-view-paper").forEach((btn) => {
    btn.addEventListener("click", () => {
      showPaperDetails(btn.dataset.paperId);
    });
  });

  // Accept
  document.querySelectorAll(".mr-accept").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await acceptAssignment(btn.dataset.id);
        await loadMyAssignments();
      } catch (err) {
        alert(err.message || "Failed to accept");
      } finally {
        btn.disabled = false;
      }
    });
  });

  // Decline
  document.querySelectorAll(".mr-decline").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentAssignmentId = btn.dataset.id;
      document.getElementById("mr-decline-modal")?.classList.remove("hidden");
    });
  });

  // Submit review
  document.querySelectorAll(".mr-submit-review").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentAssignmentId = btn.dataset.id;
      document.getElementById("mr-review-modal")?.classList.remove("hidden");
    });
  });

  // Extension — open modal and configure date picker against the current deadline
  document.querySelectorAll(".mr-extension").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.pending === "1") {
        showMrExtInfoPopup(btn);
        return;
      }
      openMrExtModal(btn);
    });
  });

  wireDeclineModal();
  wireExtensionModal();
  wireReviewModal();
}

function showMrExtInfoPopup(btn) {
  let popup = document.getElementById("mr-ext-info-modal");
  if (!popup) {
    popup = document.createElement("div");
    popup.id = "mr-ext-info-modal";
    popup.className = "lm-modal";
    popup.innerHTML = `
      <div class="lm-modal-backdrop"></div>
      <div class="lm-modal-card" style="max-width:420px;text-align:left;">
        <button type="button" class="lm-modal-close" id="mr-ext-info-close">&times;</button>
        <h3 style="margin-bottom:12px;">Extension Already Requested</h3>
        <div id="mr-ext-info-body" style="margin-bottom:18px;"></div>
        <p style="color:var(--text-secondary);font-size:.85rem;margin:0 0 18px;">Would you like to modify this request?</p>
        <div style="display:flex;gap:10px;justify-content:flex-end;">
          <button type="button" class="btn btn-secondary" id="mr-ext-info-close2">Close</button>
          <button type="button" class="btn btn-primary" id="mr-ext-info-edit">Edit Request</button>
        </div>
      </div>`;
    document.body.appendChild(popup);
  }

  const dl = btn.dataset.deadline ? new Date(btn.dataset.deadline).toLocaleDateString() : "—";
  const days = btn.dataset.extDays ? `${btn.dataset.extDays} days` : "—";
  const reason = btn.dataset.extReason || "—";
  const body = document.getElementById("mr-ext-info-body");
  if (body) {
    body.innerHTML = `
      <div class="ext-info-row"><span class="ext-info-label">Current deadline</span><span class="ext-info-val">${dl}</span></div>
      <div class="ext-info-row"><span class="ext-info-label">Requested extra</span><span class="ext-info-val">${days}</span></div>
      <div class="ext-info-row"><span class="ext-info-label">Reason</span><span class="ext-info-val" style="white-space:pre-wrap;">${esc(reason)}</span></div>`;
  }

  popup.classList.remove("hidden");
  const close = () => popup.classList.add("hidden");
  document.getElementById("mr-ext-info-close")?.addEventListener("click", close, { once: true });
  document.getElementById("mr-ext-info-close2")?.addEventListener("click", close, { once: true });
  popup.querySelector(".lm-modal-backdrop")?.addEventListener("click", close, { once: true });
  document.getElementById("mr-ext-info-edit")?.addEventListener(
    "click",
    () => {
      close();
      openMrExtModal(btn);
    },
    { once: true }
  );
}

function openMrExtModal(btn) {
  currentAssignmentId = btn.dataset.id;
  currentExtensionDeadline = btn.dataset.deadline || null;
  const modal = document.getElementById("mr-ext-modal");
  const deadlineInput = document.getElementById("mr-ext-new-deadline");
  const descEl = document.getElementById("mr-ext-current-dl");
  const reasonInput = document.getElementById("mr-ext-reason");
  const errorEl = document.getElementById("mr-ext-error");
  errorEl?.classList.add("hidden");
  if (reasonInput) reasonInput.value = btn.dataset.extReason || "";
  if (currentExtensionDeadline) {
    const currentDl = new Date(currentExtensionDeadline);
    const minDate = new Date(currentDl);
    minDate.setDate(minDate.getDate() + 1);
    if (deadlineInput) {
      deadlineInput.min = minDate.toISOString().split("T")[0];
      deadlineInput.value = btn.dataset.extDays
        ? (() => {
            const d = new Date(currentDl);
            d.setDate(d.getDate() + parseInt(btn.dataset.extDays));
            return d.toISOString().split("T")[0];
          })()
        : "";
    }
    if (descEl) descEl.textContent = `Current deadline: ${currentDl.toLocaleDateString()}`;
  } else {
    if (deadlineInput) {
      deadlineInput.min = "";
      deadlineInput.value = "";
    }
    if (descEl) descEl.textContent = "";
  }
  modal?.classList.remove("hidden");
}

function wireDeclineModal() {
  const modal = document.getElementById("mr-decline-modal");
  const close = () => modal?.classList.add("hidden");
  document.getElementById("mr-decline-close")?.addEventListener("click", close);
  modal?.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);

  document.getElementById("mr-decline-submit")?.addEventListener("click", async () => {
    const reason = document.getElementById("mr-decline-reason")?.value;
    const comments = (document.getElementById("mr-decline-comments")?.value || "").trim();
    const errorEl = document.getElementById("mr-decline-error");
    const btn = document.getElementById("mr-decline-submit");

    if (!comments) {
      if (errorEl) {
        errorEl.textContent = "Please add a comment explaining why you're declining.";
        errorEl.classList.remove("hidden");
      }
      return;
    }

    btn.disabled = true;
    errorEl?.classList.add("hidden");
    try {
      await declineAssignment(currentAssignmentId, { reason, comments });
      close();
      await loadMyAssignments();
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err.message;
        errorEl.classList.remove("hidden");
      }
    } finally {
      btn.disabled = false;
    }
  });
}

function wireExtensionModal() {
  const modal = document.getElementById("mr-ext-modal");
  const close = () => modal?.classList.add("hidden");
  document.getElementById("mr-ext-close")?.addEventListener("click", close);
  modal?.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);

  document.getElementById("mr-ext-submit")?.addEventListener("click", async () => {
    const newDeadlineStr = document.getElementById("mr-ext-new-deadline")?.value;
    const reason = document.getElementById("mr-ext-reason")?.value || "";
    const errorEl = document.getElementById("mr-ext-error");
    const btn = document.getElementById("mr-ext-submit");

    errorEl?.classList.add("hidden");

    if (!newDeadlineStr) {
      if (errorEl) {
        errorEl.textContent = "Please select a new deadline.";
        errorEl.classList.remove("hidden");
      }
      return;
    }
    if (!reason.trim()) {
      if (errorEl) {
        errorEl.textContent = "Please provide a reason.";
        errorEl.classList.remove("hidden");
      }
      return;
    }

    // Normalize both to local midnight to avoid timezone off-by-one
    const [ey, em, ed] = newDeadlineStr.split("-").map(Number);
    const newDateLocal = new Date(ey, em - 1, ed);
    const base = currentExtensionDeadline ? new Date(currentExtensionDeadline) : new Date();
    const baseLocal = new Date(base.getFullYear(), base.getMonth(), base.getDate());
    const days = Math.round((newDateLocal - baseLocal) / (1000 * 60 * 60 * 24));

    if (days <= 0) {
      if (errorEl) {
        errorEl.textContent = "New deadline must be after the current deadline.";
        errorEl.classList.remove("hidden");
      }
      return;
    }

    btn.disabled = true;
    try {
      await requestExtension(currentAssignmentId, { reason, days });
      close();
      await loadMyAssignments();
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err.message;
        errorEl.classList.remove("hidden");
      }
    } finally {
      btn.disabled = false;
    }
  });
}

function wireReviewModal() {
  const modal = document.getElementById("mr-review-modal");
  const close = () => modal?.classList.add("hidden");
  document.getElementById("mr-review-close")?.addEventListener("click", close);
  document.getElementById("mr-review-cancel")?.addEventListener("click", close);
  modal?.querySelector(".lm-modal-backdrop")?.addEventListener("click", close);

  document.getElementById("mr-review-submit")?.addEventListener("click", async () => {
    const form = document.querySelector(`.mr-review-form[data-id="${currentAssignmentId}"]`);
    const score = parseInt(form?.querySelector(".mr-score-select")?.value || "3", 10);
    const recommendation = form?.querySelector(".mr-rec-select")?.value || "accept";
    const comments = form?.querySelector(".mr-comments-area")?.value?.trim() || null;
    const errorEl = document.getElementById("mr-review-error");
    const btn = document.getElementById("mr-review-submit");

    btn.disabled = true;
    errorEl?.classList.add("hidden");
    try {
      await submitReview(currentAssignmentId, { score, comments, recommendation });
      close();
      await loadMyAssignments();
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err.message;
        errorEl.classList.remove("hidden");
      }
    } finally {
      btn.disabled = false;
    }
  });
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}
