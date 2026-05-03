import { getPaperDetails, triggerEmpiricalCheck, triggerReferenceCheck } from "../services/lab-api.js";

let previousSection = "overview";
let _empiricalPollTimer = null;
let _referencePollTimer = null;
let _autoPoller = null;
let _venueAbort = null;
let _referenceAutoStartedPaperId = null;
let _paperDetailsPreviousParent = null;

export async function showPaperDetails(paperId) {
  stopAutoPoller();
  stopEmpiricalPolling();
  stopReferencePolling();
  _referenceAutoStartedPaperId = null;
  if (_venueAbort) { _venueAbort.abort(); _venueAbort = null; }

  // Save the currently active section to know where to return
  const activeLink = document.querySelector(".sidebar-link.active");
  if (activeLink && activeLink.dataset.section) {
    previousSection = activeLink.dataset.section;
  } else if (activeLink && activeLink.dataset.ldSection) {
    // If it's the lab director sidebar
    previousSection = "ld-section-" + activeLink.dataset.ldSection;
  }

  // section-paper-details lives inside #dashboard-page. If the director page
  // is currently visible, move the section into it instead of swapping
  // containers — swapping would expose the author/reviewer sidebar & header.
  const ldPage = document.getElementById("lab-director-page");
  const dashPage = document.getElementById("dashboard-page");
  const paperSection = document.getElementById("section-paper-details");

  if (ldPage && !ldPage.classList.contains("hidden")) {
    const ldMain = ldPage.querySelector(".dash-content");
    if (ldMain && paperSection && paperSection.parentNode !== ldMain) {
      _paperDetailsPreviousParent = paperSection.parentNode;
      ldMain.appendChild(paperSection);
    }
  } else {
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
  
  renderCoAuthors(paper);

  // Overleaf Link
  const overleafCard = document.getElementById("pd-overleaf-card");
  const overleafLink = document.getElementById("pd-overleaf-link");
  const aiReviewBtn = document.getElementById("pd-ai-review-btn");

  renderEmpiricalCheck(paper.empirical_check_results, !!paper.overleaf_link, paper.paper_id);
  renderReferenceFindings(paper.reference_findings, !!paper.overleaf_link, paper.paper_id);

  const venueCard = document.getElementById("pd-venue-card");

  if (paper.overleaf_link) {
    overleafCard.style.display = "block";
    overleafLink.href = paper.overleaf_link;

    stopPolling();
    const statusEl = document.getElementById("pd-ai-review-status");
    if (statusEl) statusEl.style.display = "none";

    const freshBtn = aiReviewBtn.cloneNode(true);
    aiReviewBtn.parentNode.replaceChild(freshBtn, aiReviewBtn);
    freshBtn.addEventListener("click", () => runAiReview(paper.paper_id, paper.overleaf_link, freshBtn));

    freshBtn.style.display = paper.status === "review_done" ? "" : "none";

    resumeJobIfActive(paper.paper_id, freshBtn);

    const empDone = Array.isArray(paper.empirical_check_results) && paper.empirical_check_results.length > 0;
    const refDone = Array.isArray(paper.reference_findings) && paper.reference_findings.length > 0;

    if (!empDone || !refDone || paper.title === "Untitled") {
      startAutoPoller(paper);
    }

    // Show venue card immediately if all checks already done; otherwise poller reveals it
    if (venueCard) venueCard.style.display = empDone && refDone ? "block" : "none";
    renderVenueRequirements(paper.requirements_link);
    // Requirement: run automatically on mount/load using DB-sourced requirements_link
    if (paper.requirements_link) runVenueCheck(paper.requirements_link, paper);
  } else {
    overleafCard.style.display = "none";
    if (venueCard) venueCard.style.display = "none";
  }
}

function stopEmpiricalPolling() {
  if (_empiricalPollTimer) {
    clearInterval(_empiricalPollTimer);
    _empiricalPollTimer = null;
  }
}

function startEmpiricalPolling({ paperId, previousSignature = null, buttonEl = null, maxMs = 10 * 60 * 1000 }) {
  stopEmpiricalPolling();

  const startedAt = Date.now();
  const tick = async () => {
    if (Date.now() - startedAt > maxMs) {
      stopEmpiricalPolling();
      if (buttonEl) buttonEl.disabled = false;
      setEmpiricalStatus("Status: Still running. Refresh later.", "blue", { disableRun: false });
      return;
    }

    try {
      const paper = await getPaperDetails(paperId);
      const sig = signature(paper?.empirical_check_results);
      if (paper?.empirical_check_results && sig && sig !== previousSignature) {
        stopEmpiricalPolling();
        if (buttonEl) buttonEl.disabled = false;
        setEmpiricalStatus("Status: Completed.", "green", { disableRun: false });
        renderEmpiricalCheck(paper.empirical_check_results, !!paper.overleaf_link, paper.paper_id);
      }
    } catch (_) {
      // Keep polling; transient errors are ok.
    }
  };

  // Run immediately and then poll.
  tick();
  _empiricalPollTimer = setInterval(tick, 15000);
}

function setEmpiricalStatus(text, color, { disableRun = false } = {}) {
  const el = document.getElementById("pd-empirical-status-inline");
  if (!el) return;
  const styles = STATUS_COLORS[color] || { bg: "var(--bg-secondary, #f8fafc)", text: "var(--text-primary)" };
  el.textContent = text;
  el.style.display = text ? "block" : "none";
  el.style.background = styles.bg;
  el.style.color = styles.text;

  const runBtn = document.getElementById("pd-empirical-run-btn");
  if (runBtn) runBtn.disabled = !!disableRun;
}

function signature(obj) {
  try {
    return JSON.stringify(obj ?? null);
  } catch (_) {
    return null;
  }
}

function renderCoAuthors(paper) {
  const el = document.getElementById("pd-authors");
  if (!el) return;
  const cas = paper.co_authors;
  if (cas && cas.length > 0) {
    el.textContent = cas.map((ca) => ca.email ? `${ca.name} <${ca.email}>` : ca.name).join(", ");
  } else {
    el.textContent = paper.author_ids?.length ? `${paper.author_ids.length} author(s)` : "—";
  }
}

// ---------------------------------------------------------------------------
// Reference check polling + rendering
// ---------------------------------------------------------------------------

function stopReferencePolling() {
  if (_referencePollTimer) {
    clearInterval(_referencePollTimer);
    _referencePollTimer = null;
  }
}

function startReferencePolling({ paperId, previousSignature = null, buttonEl = null, maxMs = 10 * 60 * 1000 }) {
  stopReferencePolling();
  const startedAt = Date.now();
  const tick = async () => {
    if (Date.now() - startedAt > maxMs) {
      stopReferencePolling();
      if (buttonEl) buttonEl.disabled = false;
      setRefStatus("Status: Still running. Refresh later.", "blue", { disableRun: false });
      return;
    }
    try {
      const paper = await getPaperDetails(paperId);
      const sig = signature(paper?.reference_findings);
      if (sig !== null && sig !== previousSignature) {
        stopReferencePolling();
        if (buttonEl) buttonEl.disabled = false;
        setRefStatus("Status: Completed.", "green", { disableRun: false });
        renderReferenceFindings(paper.reference_findings, !!paper.overleaf_link, paper.paper_id);
      }
    } catch (_) {}
  };
  tick();
  _referencePollTimer = setInterval(tick, 15000);
}

async function autoStartReferenceCheck(paperId, findings, buttonEl = null) {
  if (_referenceAutoStartedPaperId === paperId) return;
  _referenceAutoStartedPaperId = paperId;

  const previousSignature = signature(findings);
  const currentRunBtn = document.getElementById("pd-ref-run-btn");
  if (currentRunBtn) currentRunBtn.disabled = true;
  setRefStatus("Status: Starting…", "blue", { disableRun: true });

  try {
    await triggerReferenceCheck(paperId);
    setRefStatus("Status: Running…", "blue", { disableRun: true });
    startReferencePolling({ paperId, previousSignature, buttonEl: currentRunBtn || buttonEl || null });
  } catch (err) {
    _referenceAutoStartedPaperId = null;
    if (currentRunBtn) currentRunBtn.disabled = false;
    setRefStatus(`Status: Failed to start — ${err.message || "unknown error"}`, "red", { disableRun: false });
  }
}

function setRefStatus(text, color, { disableRun = false } = {}) {
  const el = document.getElementById("pd-ref-status-inline");
  if (!el) return;
  const styles = STATUS_COLORS[color] || { bg: "var(--bg-secondary, #f8fafc)", text: "var(--text-primary)" };
  el.textContent = text;
  el.style.display = text ? "block" : "none";
  el.style.background = styles.bg;
  el.style.color = styles.text;

  const runBtn = document.getElementById("pd-ref-run-btn");
  if (runBtn) runBtn.disabled = !!disableRun;
}

function renderReferenceFindings(findings, hasOverleaf, paperId) {
  const statusEl = document.getElementById("pd-ref-status-inline");
  const cardEl = document.getElementById("pd-ref-card");
  const warningEl = document.getElementById("pd-ref-warning");
  const listEl = document.getElementById("pd-ref-list");
  const runBtn = document.getElementById("pd-ref-run-btn");

  if (!cardEl || !listEl) return;
  listEl.innerHTML = "";

  if (!hasOverleaf) {
    stopReferencePolling();
    _referenceAutoStartedPaperId = null;
    if (statusEl) statusEl.style.display = "none";
    cardEl.style.display = "none";
    return;
  }

  cardEl.style.display = "block";
  if (runBtn) runBtn.disabled = false;

  // Wire Re-run button (clone to remove stale listeners)
  if (runBtn) {
    const clone = runBtn.cloneNode(true);
    runBtn.parentNode.replaceChild(clone, runBtn);
    clone.addEventListener("click", async () => {
      clone.disabled = true;
      stopAutoPoller();
      setRefStatus("Status: Running…", "blue", { disableRun: true });
      const prevSig = signature(findings);
      try {
        await triggerReferenceCheck(paperId);
        setRefStatus("Status: Running…", "blue", { disableRun: true });
        startReferencePolling({ paperId, previousSignature: prevSig, buttonEl: clone });
      } catch (err) {
        clone.disabled = false;
        setRefStatus(`Status: Failed to start — ${err.message || "unknown error"}`, "red", { disableRun: false });
      }
    });
  }

  if (!Array.isArray(findings) || findings.length === 0) {
    void autoStartReferenceCheck(paperId, findings, runBtn || null);
  }

  if (!Array.isArray(findings)) {
    if (warningEl) warningEl.style.display = "none";
    const emptyEl = document.createElement("p");
    const statusText = statusEl?.textContent || "";
    if (/Status:\s*(Queued|Running)/i.test(statusText)) {
      emptyEl.textContent = "Status: Running…";
    } else {
      emptyEl.textContent = "Not run yet. Click Re-run to start.";
    }
    emptyEl.style.cssText = "color:var(--text-secondary); font-size:.875rem; margin:0;";
    listEl.appendChild(emptyEl);
    if (!/Status:\s*(Queued|Running|Starting)/i.test(statusText)) {
      setRefStatus("Status: Not run", "blue", { disableRun: false });
    }
    return;
  }

  if (findings.length === 0) {
    if (warningEl) warningEl.style.display = "none";
    const emptyEl = document.createElement("p");
    emptyEl.textContent = "No reference issues found.";
    emptyEl.style.cssText = "color:var(--text-secondary); font-size:.875rem; margin:0;";
    listEl.appendChild(emptyEl);
    setRefStatus("", "blue", { disableRun: false });
    return;
  }

  const failCount = findings.filter((f) => {
    const status = (f.status || "").toLowerCase();
    return status === "hallucinated" || status === "invalid";
  }).length;
  const unverifiedCount = findings.filter((f) => (f.status || "").toLowerCase() === "unverified").length;
  if (warningEl) {
    if (failCount > 0) {
      warningEl.textContent =
        unverifiedCount > 0
          ? `${failCount} reference(s) failed Crossref verification. ${unverifiedCount} reference(s) could not be verified yet due to Crossref rate limits or temporary issues.`
          : `${failCount} reference(s) could not be verified on Crossref.`;
      warningEl.style.display = "block";
    } else if (unverifiedCount > 0) {
      warningEl.textContent = `${unverifiedCount} reference(s) could not be verified yet due to Crossref rate limits or temporary issues.`;
      warningEl.style.display = "block";
    } else {
      warningEl.style.display = "none";
    }
  }

  for (const finding of findings) {
    const item = document.createElement("div");
    item.style.cssText = "padding:10px 14px; border-radius:8px; border:1px solid var(--border-card); background:var(--bg-page); font-size:.875rem;";

    const header = document.createElement("div");
    header.style.cssText = "display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:4px;";

    const keyEl = document.createElement("span");
    keyEl.textContent = finding.citation_key || finding.raw_entry || "Unknown";
    keyEl.style.fontWeight = "600";

    const statusNorm = (finding.status || "hallucinated").toUpperCase();
    const statusMapped =
      statusNorm === "VERIFIED" || statusNorm === "VALID" ? "PASS" :
      statusNorm === "UNVERIFIED" ? "UNCERTAIN" :
      statusNorm === "HALLUCINATED" || statusNorm === "INVALID" ? "FAIL" : "FAIL";
    const badge = makeStatusBadge(statusMapped);

    header.appendChild(keyEl);
    header.appendChild(badge);
    item.appendChild(header);

    if (finding.extracted_title) {
      const t = document.createElement("div");
      t.textContent = `Searched: "${finding.extracted_title}"`;
      t.style.cssText = "color:var(--text-secondary); margin-bottom:4px;";
      item.appendChild(t);
    }

    if (finding.reason) {
      const r = document.createElement("div");
      r.textContent = finding.reason;
      r.style.color = "var(--text-secondary)";
      item.appendChild(r);
    }

    if (finding.matched_url) {
      const a = document.createElement("a");
      a.href = finding.matched_url;
      a.target = "_blank";
      a.textContent = "View on Crossref →";
      a.style.cssText = "font-size:.8rem; color:var(--color-info,#2563eb); display:block; margin-top:6px;";
      item.appendChild(a);
    }

    listEl.appendChild(item);
  }

  setRefStatus("", "blue", { disableRun: false });
}

// ---------------------------------------------------------------------------
// Sequential auto-poller: metadata → SIGSOFT → reference → venue (URL-driven)
// ---------------------------------------------------------------------------

function stopAutoPoller() {
  if (_autoPoller) { clearInterval(_autoPoller); _autoPoller = null; }
}

function setMetadataStatus(text, color) {
  const el = document.getElementById("pd-metadata-status");
  if (!el) return;
  const styles = STATUS_COLORS[color] || { bg: "var(--bg-secondary, #f8fafc)", text: "var(--text-primary)" };
  el.textContent = text;
  el.style.display = text ? "block" : "none";
  el.style.background = styles.bg;
  el.style.color = styles.text;
}

function startAutoPoller(paper) {
  stopAutoPoller();
  const paperId = paper.paper_id;
  const startedAt = Date.now();

  // Phase tracking
  const metaNeedsUpdate = !paper.title || paper.title === "Untitled";
  let empSig = signature(paper.empirical_check_results);
  let refSig = signature(paper.reference_findings);
  let metaDone = !metaNeedsUpdate;
  let empDone = Array.isArray(paper.empirical_check_results) && paper.empirical_check_results.length > 0;
  let refDone = Array.isArray(paper.reference_findings) && paper.reference_findings.length > 0;

  // Initial status banners — sequential phrasing
  if (metaNeedsUpdate) setMetadataStatus("Extracting metadata from Overleaf…", "blue");
  if (!empDone) setEmpiricalStatus(metaDone ? "Status: Running…" : "Status: Queued…", "blue", { disableRun: true });
  if (!refDone) setRefStatus(empDone ? "Status: Running…" : "Status: Queued…", "blue", { disableRun: false });

  const tick = async () => {
    if (Date.now() - startedAt > 5 * 60 * 1000) { stopAutoPoller(); return; }
    try {
      const p = await getPaperDetails(paperId);

      // Phase 1 — metadata
      if (!metaDone && p.title && p.title !== "Untitled") {
        metaDone = true;
        setText("pd-title", p.title);
        setText("pd-desc", p.short_description || "No description provided.");
        setText("pd-subject", p.subject_area || "—");
        setText("pd-keywords", p.keywords?.length ? p.keywords.join(", ") : "—");
        renderCoAuthors(p);
        setMetadataStatus("Metadata extracted.", "green");
        setEmpiricalStatus("Status: Running…", "blue", { disableRun: true });
      }

      // Phase 2 — SIGSOFT (runs in parallel with metadata on backend; UI shows it after)
      const newEmpSig = signature(p.empirical_check_results);
      if (!empDone && newEmpSig !== empSig && Array.isArray(p.empirical_check_results) && p.empirical_check_results.length > 0) {
        empSig = newEmpSig;
        empDone = true;
        setEmpiricalStatus("Status: Completed.", "green", { disableRun: false });
        renderEmpiricalCheck(p.empirical_check_results, !!p.overleaf_link, p.paper_id);
        if (!refDone) setRefStatus("Status: Running…", "blue", { disableRun: false });
      }

      // Phase 3 — reference (shown as running only after SIGSOFT done)
      const newRefSig = signature(p.reference_findings);
      if (!refDone && newRefSig !== refSig && Array.isArray(p.reference_findings) && p.reference_findings.length > 0) {
        refSig = newRefSig;
        refDone = true;
        setRefStatus("Status: Completed.", "green", { disableRun: false });
        renderReferenceFindings(p.reference_findings, !!p.overleaf_link, p.paper_id);
        // Phase 4 — venue card appears ready for URL input
        const venueCard = document.getElementById("pd-venue-card");
        if (venueCard) venueCard.style.display = "block";
      }

      if (metaDone && empDone && refDone) stopAutoPoller();
    } catch (_) {}
  };

  tick();
  _autoPoller = setInterval(tick, 15000);
}

// ---------------------------------------------------------------------------
// Venue compliance — auto-runs on URL input blur (phase 4)
// ---------------------------------------------------------------------------

function setVenueStatus(text, color) {
  const el = document.getElementById("pd-venue-check-status");
  if (!el) return;
  const styles = STATUS_COLORS[color] || { bg: "var(--bg-secondary, #f8fafc)", text: "var(--text-primary)" };
  el.textContent = text;
  el.style.display = text ? "block" : "none";
  el.style.background = styles.bg;
  el.style.color = styles.text;
}

function renderVenueCompliance(data) {
  const listEl = document.getElementById("pd-venue-compliance-list");
  if (!listEl) return;
  listEl.innerHTML = "";

  const issues = data.issues || [];
  if (!issues.length) {
    const p = document.createElement("p");
    p.textContent = data.summary || "No issues found.";
    p.style.cssText = "font-size:.875rem; color:var(--text-secondary); margin:0;";
    listEl.appendChild(p);
    return;
  }

  for (const issue of issues) {
    const row = document.createElement("div");
    row.style.cssText = "display:flex; justify-content:space-between; align-items:flex-start; gap:12px; padding:10px 14px; border-radius:8px; border:1px solid var(--border-card); background:var(--bg-page); font-size:.875rem;";

    const left = document.createElement("div");
    left.style.flex = "1";

    const fieldEl = document.createElement("div");
    fieldEl.textContent = issue.field || "";
    fieldEl.style.cssText = "font-weight:600; margin-bottom:3px;";

    const msgEl = document.createElement("div");
    msgEl.textContent = issue.message || "";
    msgEl.style.color = "var(--text-secondary)";

    left.appendChild(fieldEl);
    left.appendChild(msgEl);

    const statusKey = issue.status === "PASS" ? "PASS" : issue.status === "FAIL" ? "FAIL" : "UNCERTAIN";
    const badge = makeStatusBadge(statusKey);

    row.appendChild(left);
    row.appendChild(badge);
    listEl.appendChild(row);
  }

  // Summary row
  const sum = document.createElement("div");
  sum.textContent = data.summary || "";
  sum.style.cssText = `font-size:.82rem; font-weight:600; padding:8px 14px; border-radius:8px; margin-top:4px; background:${data.desk_rejection_risk ? "var(--color-error-bg,#fef2f2)" : "var(--color-success-bg,#f0fdf4)"}; color:${data.desk_rejection_risk ? "var(--color-error,#dc2626)" : "var(--color-success,#16a34a)"};`;
  listEl.appendChild(sum);
}

async function runVenueCheck(url, paper) {
  if (!url || !url.startsWith("http")) return;
  setVenueStatus("Checking venue compliance…", "blue");

  const paperPayload = {
    text_length_pages: null,
    has_author_names: Array.isArray(paper.author_ids) && paper.author_ids.length > 0,
    has_data_statement: false,
  };

  if (_venueAbort) _venueAbort.abort();
  _venueAbort = new AbortController();

  try {
    const resp = await fetch(`${AGENT_BASE}/api/v1/venue-compliance`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, paper: paperPayload }),
      signal: _venueAbort.signal,
    });
    const data = await resp.json();

    if (data.status === "needs_valid_url") {
      setVenueStatus(data.message || "Could not find submission criteria on this page.", "red");
      return;
    }

    renderVenueCompliance(data);
    setVenueStatus(
      data.desk_rejection_risk ? "Compliance issues found — review below." : "Paper passes all detectable venue requirements.",
      data.desk_rejection_risk ? "red" : "green"
    );
  } catch (err) {
    if (err.name !== "AbortError") {
      setVenueStatus("Venue check failed. Verify the URL and try again.", "red");
    }
  }
}

function renderVenueRequirements(url) {
  const row = document.getElementById("pd-venue-requirements-row");
  const textEl = document.getElementById("pd-venue-requirements-link");
  const openEl = document.getElementById("pd-venue-requirements-open");
  if (!row || !textEl || !openEl) return;

  const normalized = (url || "").trim();
  if (!normalized) {
    textEl.textContent = "No requirements link found for this paper’s venue.";
    openEl.style.display = "none";
    return;
  }

  textEl.textContent = normalized;
  openEl.href = normalized;
  openEl.style.display = "inline-flex";
}

function renderEmpiricalCheck(results, hasOverleaf, paperId) {
  const statusEl = document.getElementById("pd-empirical-status-inline");
  const cardEl = document.getElementById("pd-empirical-card");
  const summaryEl = document.getElementById("pd-empirical-summary");
  const listEl = document.getElementById("pd-empirical-list");
  const runBtn = document.getElementById("pd-empirical-run-btn");

  if (!statusEl || !cardEl || !summaryEl || !listEl) return;

  listEl.innerHTML = "";
  summaryEl.textContent = "";

  if (!hasOverleaf) {
    stopEmpiricalPolling();
    if (runBtn) runBtn.disabled = true;
    statusEl.style.display = "none";
    cardEl.style.display = "none";
    return;
  }

  // Ensure card is visible (even if not run yet) when an Overleaf source exists.
  cardEl.style.display = "block";
  if (runBtn) runBtn.disabled = false;

  // Wire the re-run button (clone to remove old listeners).
  if (runBtn) {
    const clone = runBtn.cloneNode(true);
    runBtn.parentNode.replaceChild(clone, runBtn);
    clone.addEventListener("click", async () => {
      clone.disabled = true;
      stopAutoPoller();
      setEmpiricalStatus("Status: Running…", "blue", { disableRun: true });
      const prevSig = signature(results);
      try {
        await triggerEmpiricalCheck(paperId);
        setEmpiricalStatus("Status: Running…", "blue", { disableRun: true });
        startEmpiricalPolling({ paperId, previousSignature: prevSig, buttonEl: clone });
      } catch (err) {
        clone.disabled = false;
        setEmpiricalStatus(`Status: Failed to start — ${err.message || "unknown error"}`, "red", { disableRun: false });
      }
    });
  }

  if (!Array.isArray(results) || results.length === 0) {
    const statusText = statusEl?.textContent || "";
    if (/Status:\s*(Queued|Running)/i.test(statusText)) {
      summaryEl.textContent = "Status: Running…";
      if (runBtn) runBtn.disabled = true;
    } else {
      summaryEl.textContent = "Not run yet. Click Re-run to start the SIGSOFT check.";
    }
    listEl.innerHTML = "";
    if (!/Status:\s*(Queued|Running)/i.test(statusText)) {
      setEmpiricalStatus("Status: Not run", "blue", { disableRun: false });
    }
    return;
  }

  // Hide inline status once we have results.
  setEmpiricalStatus("", "blue", { disableRun: false });

  const standardNames = results.map((r) => r?.standard_name).filter(Boolean);
  const flatChecks = results.flatMap((r) => (Array.isArray(r?.checks) ? r.checks : []));
  const totals = countCheckStatuses(flatChecks);
  summaryEl.textContent =
    `Required standards: ${standardNames.join(", ")} · ` +
    `Essential/Desirable checks: ${totals.total} ` +
    `(PASS ${totals.PASS}, FAIL ${totals.FAIL}, UNCERTAIN ${totals.UNCERTAIN})`;

  for (const standard of results) {
    const checks = Array.isArray(standard?.checks) ? standard.checks : [];
    const essential = checks.filter((c) => c?.severity === "Essential");
    const desirable = checks.filter((c) => c?.severity === "Desirable");

    const essentialCounts = countCheckStatuses(essential);
    const desirableCounts = countCheckStatuses(desirable);

    const overall =
      essentialCounts.FAIL > 0 ? "FAIL" : essentialCounts.UNCERTAIN > 0 ? "UNCERTAIN" : "PASS";

    const details = document.createElement("details");
    details.style.border = "1px solid var(--border-card)";
    details.style.borderRadius = "10px";
    details.style.padding = "12px 14px";
    details.style.background = "var(--bg-page)";

    const summary = document.createElement("summary");
    summary.style.cursor = "pointer";
    summary.style.listStyle = "none";
    summary.style.display = "flex";
    summary.style.alignItems = "center";
    summary.style.justifyContent = "space-between";
    summary.style.gap = "10px";

    const left = document.createElement("div");
    left.style.minWidth = "0";

    const title = document.createElement("div");
    title.textContent = standard?.standard_name || "SIGSOFT Standard";
    title.style.fontWeight = "600";
    title.style.marginBottom = "2px";

    const meta = document.createElement("div");
    meta.style.fontSize = ".8rem";
    meta.style.color = "var(--text-secondary)";
    meta.textContent =
      `Essential: PASS ${essentialCounts.PASS}, FAIL ${essentialCounts.FAIL}, UNCERTAIN ${essentialCounts.UNCERTAIN}` +
      ` · Desirable: PASS ${desirableCounts.PASS}, FAIL ${desirableCounts.FAIL}, UNCERTAIN ${desirableCounts.UNCERTAIN}`;

    left.appendChild(title);
    left.appendChild(meta);

    const badge = makeStatusBadge(overall);
    summary.appendChild(left);
    summary.appendChild(badge);

    details.appendChild(summary);

    const body = document.createElement("div");
    body.style.marginTop = "12px";
    body.style.display = "flex";
    body.style.flexDirection = "column";
    body.style.gap = "8px";

    for (const check of checks) {
      const row = document.createElement("div");
      row.style.display = "flex";
      row.style.alignItems = "flex-start";
      row.style.justifyContent = "space-between";
      row.style.gap = "12px";
      row.style.padding = "10px 12px";
      row.style.border = "1px solid var(--border-card)";
      row.style.borderRadius = "10px";
      row.style.background = "var(--bg-card)";

      const main = document.createElement("div");
      main.style.minWidth = "0";
      main.style.flex = "1";

      const line1 = document.createElement("div");
      line1.style.display = "flex";
      line1.style.alignItems = "center";
      line1.style.gap = "8px";
      line1.style.flexWrap = "wrap";

      const id = document.createElement("span");
      id.textContent = check?.id ? `${check.id}` : "";
      id.style.fontFamily = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace";
      id.style.fontSize = ".78rem";
      id.style.color = "var(--text-secondary)";

      const sev = document.createElement("span");
      sev.textContent = check?.severity || "";
      sev.style.fontSize = ".78rem";
      sev.style.color = "var(--text-secondary)";

      const criterion = document.createElement("div");
      criterion.textContent = check?.criterion || "";
      criterion.style.fontWeight = "500";
      criterion.style.marginTop = "4px";
      criterion.style.wordBreak = "break-word";

      const evidence = document.createElement("div");
      evidence.textContent = check?.evidence ? `Evidence: ${check.evidence}` : "";
      evidence.style.marginTop = "6px";
      evidence.style.fontSize = ".82rem";
      evidence.style.color = "var(--text-secondary)";
      evidence.style.wordBreak = "break-word";

      line1.appendChild(makeStatusBadge(check?.status));
      if (id.textContent) line1.appendChild(id);
      if (sev.textContent) line1.appendChild(sev);

      main.appendChild(line1);
      main.appendChild(criterion);
      if (evidence.textContent) main.appendChild(evidence);

      row.appendChild(main);
      body.appendChild(row);
    }

    details.appendChild(body);
    listEl.appendChild(details);
  }
}

function countCheckStatuses(checks) {
  const out = { PASS: 0, FAIL: 0, UNCERTAIN: 0, total: 0 };
  for (const c of checks) {
    const s = c?.status;
    if (s === "PASS" || s === "FAIL" || s === "UNCERTAIN") {
      out[s] += 1;
      out.total += 1;
    }
  }
  return out;
}

function makeStatusBadge(status) {
  const normalized = status === "PASS" || status === "FAIL" || status === "UNCERTAIN" ? status : "FAIL";
  const color =
    normalized === "PASS" ? STATUS_COLORS.green : normalized === "FAIL" ? STATUS_COLORS.red : STATUS_COLORS.blue;
  const el = document.createElement("span");
  el.textContent = normalized;
  el.style.display = "inline-flex";
  el.style.alignItems = "center";
  el.style.gap = "6px";
  el.style.padding = "3px 8px";
  el.style.borderRadius = "999px";
  el.style.fontSize = ".75rem";
  el.style.fontWeight = "600";
  el.style.background = color.bg;
  el.style.color = color.text;
  el.style.whiteSpace = "nowrap";
  return el;
}

function goBack() {
  stopAutoPoller();
  stopEmpiricalPolling();
  stopReferencePolling();
  stopPolling();
  if (_venueAbort) { _venueAbort.abort(); _venueAbort = null; }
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
    // Restore section-paper-details to its original home inside #dashboard-page
    const paperSection = document.getElementById("section-paper-details");
    if (paperSection && _paperDetailsPreviousParent) {
      _paperDetailsPreviousParent.appendChild(paperSection);
      _paperDetailsPreviousParent = null;
    }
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
      const position = data.queue_position || progress.queue_position;
      setReviewStatus(position ? `AI Review: Queued (#${position})…` : "AI Review: Queued…", "blue");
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
    if (!res.ok) {
      const detail = data.detail || {};
      throw new Error(detail.message || data.error || `Agent error ${res.status}`);
    }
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
