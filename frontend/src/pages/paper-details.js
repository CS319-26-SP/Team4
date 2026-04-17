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
  if (paper.overleaf_link) {
    overleafCard.style.display = "block";
    overleafLink.href = paper.overleaf_link;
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
