// ---------------------------------------------------------------------------
// evaluate-reviewer.js — Author: evaluate reviewers after review is complete
// ---------------------------------------------------------------------------
import {
  getEvaluationQuestions,
  getReviewersToEvaluate,
  submitEvaluation,
} from "../services/lab-api.js";
import { fetchPapers } from "./papers.js";

let questions = [];

export async function showEvaluateReviewer() {
  const section = document.getElementById("section-evaluate-reviewer");
  if (!section) return;

  section.innerHTML = `
    <div class="section-header">
      <h2>Evaluate Reviewers</h2>
    </div>
    <p class="section-desc">Rate the quality of reviews you received. Reviewer identities are kept anonymous.</p>
    <div id="er-papers-list" class="er-papers-list">
      <div class="mr-loading">Loading...</div>
    </div>

    <!-- Evaluation modal -->
    <div class="lm-modal hidden" id="er-modal">
      <div class="lm-modal-backdrop"></div>
      <div class="lm-modal-card er-modal-card">
        <button type="button" class="lm-modal-close" id="er-modal-close">&times;</button>
        <div class="er-modal-header">
          <h3 id="er-modal-title">Evaluate Reviewer</h3>
          <p class="lm-modal-desc" id="er-modal-subtitle"></p>
        </div>
        <div id="er-questions-list" class="er-questions-list"></div>
        <div class="er-modal-footer">
          <div class="form-group" style="flex:1;">
            <label class="am-label">Comments (optional)</label>
            <textarea id="er-comments" class="ld-input" rows="2" placeholder="Any additional feedback..."></textarea>
          </div>
          <div class="am-modal-error hidden" id="er-modal-error"></div>
          <button type="button" class="btn btn-primary er-modal-submit-btn" id="er-submit-btn">Submit Evaluation</button>
        </div>
      </div>
    </div>
  `;

  try {
    questions = await getEvaluationQuestions();
  } catch {
    questions = [];
  }

  await loadPapers();
  wireModal();
}

async function loadPapers() {
  const list = document.getElementById("er-papers-list");
  if (!list) return;

  let papers;
  try {
    papers = await fetchPapers("author");
  } catch {
    list.innerHTML = '<div class="activity-empty">Failed to load papers.</div>';
    return;
  }

  const candidates = papers.filter((p) => p.status !== "draft");
  if (!candidates.length) {
    list.innerHTML = '<div class="activity-empty">No submitted papers found.</div>';
    return;
  }

  // Fetch reviewers for all candidates in parallel, then only show papers with results
  const results = await Promise.all(
    candidates.map(async (p) => {
      try {
        const reviewers = await getReviewersToEvaluate(p.paper_id);
        return { paper: p, reviewers };
      } catch {
        return { paper: p, reviewers: [] };
      }
    })
  );

  const withReviewers = results.filter((r) => r.reviewers.length > 0);

  if (!withReviewers.length) {
    list.innerHTML = '<div class="activity-empty">No completed reviews to evaluate yet.</div>';
    return;
  }

  list.innerHTML = withReviewers
    .map(({ paper, reviewers }) => {
      const chips = reviewers
        .map((r) =>
          r.already_evaluated
            ? `<span class="er-reviewer-chip evaluated">${escapeHtml(r.masked_name)}<span class="er-done-badge">Evaluated</span></span>`
            : `<button class="btn btn-primary btn-sm er-evaluate-btn"
                data-paper-id="${paper.paper_id}"
                data-paper-title="${escapeHtml(paper.title)}"
                data-reviewer-id="${r.reviewer_id}"
                data-reviewer-name="${escapeHtml(r.masked_name)}">
                Evaluate ${escapeHtml(r.masked_name)}
              </button>`
        )
        .join("");

      return `
        <div class="er-paper-card">
          <div class="er-paper-header">
            <span class="er-paper-title">${escapeHtml(paper.title)}</span>
            <span class="status-badge ${paper.status.replace(/ /g, "_")}">${paper.status.replace(/_/g, " ")}</span>
          </div>
          <div class="er-reviewers-wrap">${chips}</div>
        </div>`;
    })
    .join("");

  document.querySelectorAll(".er-evaluate-btn").forEach((btn) => {
    btn.addEventListener("click", () => openModal(btn));
  });
}

function openModal(btn) {
  const paperId = btn.dataset.paperId;
  const paperTitle = btn.dataset.paperTitle;
  const reviewerId = btn.dataset.reviewerId;
  const reviewerName = btn.dataset.reviewerName;

  const modal = document.getElementById("er-modal");
  if (!modal) return;

  document.getElementById("er-modal-title").textContent = `Evaluate ${reviewerName}`;
  document.getElementById("er-modal-subtitle").textContent = paperTitle;
  document.getElementById("er-comments").value = "";
  setError("");

  const qList = document.getElementById("er-questions-list");
  if (!questions.length) {
    qList.innerHTML = '<p class="activity-empty">Evaluation questions not available.</p>';
  } else {
    qList.innerHTML = `<div class="er-questions-grid">${questions
      .map(
        (q, i) => `
      <div class="er-question-row">
        <p class="er-question-text">${i + 1}. ${escapeHtml(q.question_text)}</p>
        <div class="er-stars" data-question-index="${i}" data-max="${q.max_score}">
          ${Array.from(
            { length: q.max_score },
            (_, s) => `
            <button type="button" class="er-star" data-value="${s + 1}" aria-label="${s + 1} star">&#9733;</button>
          `
          ).join("")}
        </div>
      </div>`
      )
      .join("")}</div>`;

    qList.querySelectorAll(".er-stars").forEach((stars) => wireStars(stars));
  }

  modal.dataset.paperId = paperId;
  modal.dataset.reviewerId = reviewerId;
  modal.classList.remove("hidden");
}

function wireStars(starsEl) {
  const btns = starsEl.querySelectorAll(".er-star");
  btns.forEach((btn) => {
    btn.addEventListener("mouseenter", () => highlight(starsEl, +btn.dataset.value));
    btn.addEventListener("mouseleave", () => highlight(starsEl, +starsEl.dataset.selected || 0));
    btn.addEventListener("click", () => {
      starsEl.dataset.selected = btn.dataset.value;
      highlight(starsEl, +btn.dataset.value);
    });
  });
}

function highlight(starsEl, upTo) {
  starsEl.querySelectorAll(".er-star").forEach((btn) => {
    btn.classList.toggle("active", +btn.dataset.value <= upTo);
  });
}

function wireModal() {
  const modal = document.getElementById("er-modal");
  const closeBtn = document.getElementById("er-modal-close");
  const submitBtn = document.getElementById("er-submit-btn");
  const backdrop = modal?.querySelector(".lm-modal-backdrop");

  closeBtn?.addEventListener("click", () => modal.classList.add("hidden"));
  backdrop?.addEventListener("click", () => modal.classList.add("hidden"));
  submitBtn?.addEventListener("click", () => handleSubmit(modal));
}

async function handleSubmit(modal) {
  const paperId = modal.dataset.paperId;
  const reviewerId = modal.dataset.reviewerId;
  const comments = document.getElementById("er-comments").value.trim() || null;

  const starGroups = document.querySelectorAll("#er-questions-list .er-stars");
  const scores = [];
  let missing = false;
  starGroups.forEach((g) => {
    const val = +g.dataset.selected || 0;
    if (!val) missing = true;
    scores.push(val);
  });

  if (missing) {
    setError("Please rate all questions before submitting.");
    return;
  }

  const submitBtn = document.getElementById("er-submit-btn");
  submitBtn.disabled = true;
  submitBtn.textContent = "Submitting...";
  setError("");

  try {
    await submitEvaluation(paperId, { reviewer_id: reviewerId, scores, comments });
    modal.classList.add("hidden");
    const btn = document.querySelector(
      `.er-evaluate-btn[data-paper-id="${paperId}"][data-reviewer-id="${reviewerId}"]`
    );
    if (btn) {
      const chip = document.createElement("span");
      chip.className = "er-reviewer-chip evaluated";
      chip.innerHTML = `${escapeHtml(btn.dataset.reviewerName)}<span class="er-done-badge">Evaluated</span>`;
      btn.replaceWith(chip);
    }
  } catch (err) {
    setError(err.message || "Failed to submit evaluation.");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Submit Evaluation";
  }
}

function setError(msg) {
  const el = document.getElementById("er-modal-error");
  if (!el) return;
  el.textContent = msg;
  el.classList.toggle("hidden", !msg);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
