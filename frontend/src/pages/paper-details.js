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

    // Reset status from any previous view
    const statusEl = document.getElementById("pd-ai-review-status");
    if (statusEl) statusEl.style.display = "none";

    const freshBtn = aiReviewBtn.cloneNode(true);
    aiReviewBtn.parentNode.replaceChild(freshBtn, aiReviewBtn);
    freshBtn.addEventListener("click", () => runAiReview(paper.overleaf_link, freshBtn));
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

let _reviewPoll = null;

async function runAiReview(overleafUrl, btn) {
  if (_reviewPoll) { clearInterval(_reviewPoll); _reviewPoll = null; }
  btn.disabled = true;
  setReviewStatus("AI Review: In Progress…", "blue");

  let jobId;
  try {
    const res = await fetch(`${AGENT_BASE}/api/v1/submissions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ overleaf_url: overleafUrl, add_comments: true, advanced_comments: true }),
    });
    if (!res.ok) throw new Error(`Agent error ${res.status}`);
    jobId = (await res.json()).job_id;
  } catch (err) {
    setReviewStatus(`AI Review: Failed — ${err.message || "Could not reach agent"}`, "red");
    btn.disabled = false;
    return;
  }

  _reviewPoll = setInterval(async () => {
    try {
      const res = await fetch(`${AGENT_BASE}/api/v1/jobs/${jobId}`);
      if (!res.ok) throw new Error(`Poll error ${res.status}`);
      const job = await res.json();

      if (job.status === "completed") {
        clearInterval(_reviewPoll); _reviewPoll = null;
        btn.disabled = false;
        setReviewStatus("AI Review: Done — comments posted to Overleaf", "green");
      } else if (job.status === "failed") {
        clearInterval(_reviewPoll); _reviewPoll = null;
        btn.disabled = false;
        setReviewStatus(`AI Review: Failed — ${job.error || "Unknown error"}`, "red");
      }
    } catch (err) {
      clearInterval(_reviewPoll); _reviewPoll = null;
      btn.disabled = false;
      setReviewStatus(`AI Review: Failed — ${err.message}`, "red");
    }
  }, 3000);
}
