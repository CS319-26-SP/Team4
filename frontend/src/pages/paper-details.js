import { getPaperDetails } from "../services/lab-api.js";

let previousSection = "overview";

export async function showPaperDetails(paperId) {
  // Save the currently active section to know where to return
  const activeLink = document.querySelector(".sidebar-link.active");
  if (activeLink && activeLink.dataset.section) {
    previousSection = activeLink.dataset.section;
  } else if (activeLink && activeLink.dataset.ldSection) {
    // If it's the lab director sidebar
    previousSection = "ld-section-" + activeLink.dataset.ldSection;
  }

  // section-paper-details lives inside #dashboard-page. If the director page
  // is currently visible, swap containers so the section is actually shown.
  const ldPage = document.getElementById("lab-director-page");
  const dashPage = document.getElementById("dashboard-page");
  if (ldPage && !ldPage.classList.contains("hidden")) {
    ldPage.classList.add("hidden");
    dashPage?.classList.remove("hidden");
  }

  // Hide all sections, show paper details
  document.querySelectorAll(".dash-section").forEach((s) => s.classList.add("hidden"));
  const target = document.getElementById("section-paper-details");
  if (target) {
    target.classList.remove("hidden");
    target.style.animation = "none";
    // eslint-disable-next-line no-void
    void target.offsetHeight;
    target.style.animation = "";
  }

  // Update Topbar
  const titleEl = document.getElementById("topbar-title");
  if (titleEl) titleEl.textContent = "Paper Details";
  const ldTitleEl = document.getElementById("ld-topbar-title");
  if (ldTitleEl) ldTitleEl.textContent = "Paper Details";

  // Show loading state while fetching
  document.getElementById("pd-title").textContent = "Loading paper...";
  document.getElementById("pd-desc").textContent = "Please wait...";

  try {
    const paper = await getPaperDetails(paperId);
    renderPaper(paper);
  } catch (err) {
    document.getElementById("pd-title").textContent = "Error";
    document.getElementById("pd-desc").textContent = err.message || "Failed to load paper details.";
  }

  // Wire back button
  const backBtn = document.getElementById("pd-back-btn");
  if (backBtn) {
    // Remove old listeners by cloning
    const clone = backBtn.cloneNode(true);
    backBtn.parentNode.replaceChild(clone, backBtn);
    clone.addEventListener("click", goBack);
  }
}

function renderPaper(paper) {
  // Header
  setText("pd-title", paper.title);
  
  const statusEl = document.getElementById("pd-status");
  if (statusEl) {
    statusEl.textContent = (paper.status || "Unknown").replace(/_/g, " ");
    statusEl.className = `am-status ${paper.status || "pending"}`;
  }

  setText("pd-version", `Version ${paper.version || "v1.0"}`);
  setText("pd-submitted", paper.submitted_at ? `Submitted: ${new Date(paper.submitted_at).toLocaleDateString()}` : "");

  // Metadata
  setText("pd-desc", paper.short_description || "No description provided.");
  setText("pd-subject", paper.subject_area || "—");
  setText("pd-keywords", paper.keywords && paper.keywords.length ? paper.keywords.join(", ") : "—");
  setText("pd-venue", paper.venue_id ? "Attached to Venue" : "—"); // In a real app we'd fetch venue name
  
  // Co-authors (mock or read if backend returns them in paper object)
  setText("pd-authors", paper.author_ids ? `${paper.author_ids.length} Author(s)` : "—");

  // Overleaf Link
  const overleafCard = document.getElementById("pd-overleaf-card");
  const overleafLink = document.getElementById("pd-overleaf-link");
  const aiReviewBtn = document.getElementById("pd-ai-review-btn");

  if (paper.overleaf_link) {
    overleafCard.style.display = "block";
    overleafLink.href = paper.overleaf_link;

    // Reset status bar and stop any previous poll
    stopPolling();
    const statusEl = document.getElementById("pd-ai-review-status");
    if (statusEl) statusEl.style.display = "none";

    const freshBtn = aiReviewBtn.cloneNode(true);
    aiReviewBtn.parentNode.replaceChild(freshBtn, aiReviewBtn);
    freshBtn.addEventListener("click", () => runAiReview(paper.paper_id, paper.overleaf_link, freshBtn));

    // Resume polling if a job was running before the page refresh
    resumeJobIfActive(paper.paper_id, freshBtn);
  } else {
    overleafCard.style.display = "none";
  }
}

function goBack() {
  // Hide all sections
  document.querySelectorAll(".dash-section").forEach((s) => s.classList.add("hidden"));

  // Try to find the section matching `previousSection`
  let target = document.getElementById(`section-${previousSection}`) || document.getElementById(previousSection);

  // Fallback to overview if we couldn't find it
  if (!target) {
    const isDirectorHere = localStorage.getItem("active_lab_is_director") === "1";
    target = document.getElementById(isDirectorHere ? "ld-section-overview" : "section-overview");
  }

  // Swap page containers back if we're returning to a director section
  const goingToDirector = target && target.id.startsWith("ld-section-");
  const ldPage = document.getElementById("lab-director-page");
  const dashPage = document.getElementById("dashboard-page");
  if (goingToDirector && ldPage) {
    dashPage?.classList.add("hidden");
    ldPage.classList.remove("hidden");
  }

  if (target) {
    target.classList.remove("hidden");
    target.style.animation = "none";
    // eslint-disable-next-line no-void
    void target.offsetHeight;
    target.style.animation = "";
  }

  // Restore Topbar title based on active sidebar link
  const activeLink = document.querySelector(".sidebar-link.active span");
  const titleEl = document.getElementById("topbar-title");
  if (titleEl && activeLink) {
    titleEl.textContent = activeLink.textContent;
  }
  const ldTitleEl = document.getElementById("ld-topbar-title");
  if (ldTitleEl && activeLink) {
    ldTitleEl.textContent = activeLink.textContent;
  }
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

const AGENT_BASE = import.meta.env.VITE_AGENT_BASE ?? "http://localhost:8001";

const STATUS_COLORS = {
  blue:  { bg: "var(--color-info-bg, #eff6ff)",    text: "var(--color-info, #2563eb)" },
  green: { bg: "var(--color-success-bg, #f0fdf4)", text: "var(--color-success, #16a34a)" },
  red:   { bg: "var(--color-error-bg, #fef2f2)",   text: "var(--color-error, #dc2626)" },
};

function setReviewStatus(text, color) {
  const el = document.getElementById("pd-ai-review-status");
  if (!el) return;
  const styles = STATUS_COLORS[color] || { bg: "var(--bg-secondary, #f8fafc)", text: "var(--text-primary)" };
  el.textContent = text;
  el.style.display = "block";
  el.style.background = styles.bg;
  el.style.color = styles.text;
}

function jobStorageKey(paperId) {
  return `ai_review_job_${paperId}`;
}

function saveJob(paperId, jobId) {
  localStorage.setItem(jobStorageKey(paperId), jobId);
}

function clearJob(paperId) {
  localStorage.removeItem(jobStorageKey(paperId));
}

function loadJob(paperId) {
  return localStorage.getItem(jobStorageKey(paperId));
}

let _pollTimer = null;

function stopPolling() {
  if (_pollTimer) {
    clearInterval(_pollTimer);
    _pollTimer = null;
  }
}

async function pollJobStatus(paperId, jobId, btn) {
  try {
    const res = await fetch(`${AGENT_BASE}/api/v1/jobs/${jobId}`);
    if (!res.ok) {
      stopPolling();
      clearJob(paperId);
      setReviewStatus("AI Review: Failed — job not found", "red");
      btn.disabled = false;
      return;
    }
    const data = await res.json();
    const progress = data.progress || {};
    const status = data.status;

    if (status === "queued") {
      setReviewStatus("AI Review: Queued…", "blue");
    } else if (status === "running") {
      const findings = progress.total_findings || 0;
      const posted = progress.comments_posted || 0;
      const msg = findings > 0
        ? `AI Review: Reviewing… (${findings} findings, ${posted} comments posted)`
        : "AI Review: Reviewing…";
      setReviewStatus(msg, "blue");
    } else if (status === "completed") {
      stopPolling();
      clearJob(paperId);
      const posted = progress.comments_posted || 0;
      setReviewStatus(`AI Review: Done — ${posted} comment${posted !== 1 ? "s" : ""} posted to Overleaf`, "green");
      btn.disabled = false;
    } else if (status === "failed") {
      stopPolling();
      clearJob(paperId);
      setReviewStatus(`AI Review: Failed — ${data.error || "unknown error"}`, "red");
      btn.disabled = false;
    }
  } catch (err) {
    // network hiccup — keep polling
  }
}

function startPolling(paperId, jobId, btn) {
  stopPolling();
  pollJobStatus(paperId, jobId, btn);
  _pollTimer = setInterval(() => pollJobStatus(paperId, jobId, btn), 4000);
}

async function runAiReview(paperId, overleafUrl, btn) {
  stopPolling();
  clearJob(paperId);
  btn.disabled = true;
  setReviewStatus("AI Review: Starting…", "blue");

  try {
    const res = await fetch(`${AGENT_BASE}/api/v1/submissions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ overleaf_url: overleafUrl, add_comments: true }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `Agent error ${res.status}`);
    const jobId = data.job_id;
    if (!jobId) throw new Error("No job_id returned from agent");
    saveJob(paperId, jobId);
    startPolling(paperId, jobId, btn);
  } catch (err) {
    setReviewStatus(`AI Review: Failed — ${err.message || "Could not reach agent"}`, "red");
    btn.disabled = false;
  }
}

function resumeJobIfActive(paperId, btn) {
  const jobId = loadJob(paperId);
  if (!jobId) return;
  btn.disabled = true;
  setReviewStatus("AI Review: Resuming…", "blue");
  startPolling(paperId, jobId, btn);
}
