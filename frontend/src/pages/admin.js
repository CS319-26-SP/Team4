// ---------------------------------------------------------------------------
// admin.js — /admin page: password gate + pending-lab-request review.
//
// This page has no entry from anywhere in the app — the only way in is to
// type /admin into the URL bar. It uses its own token in sessionStorage.
// ---------------------------------------------------------------------------
import {
  adminLogin,
  approveLabRequest,
  clearAdminToken,
  declineLabRequest,
  deleteLab,
  fetchAllLabs,
  fetchLabRequests,
  isAdminAuthenticated,
} from "../services/admin-api.js";

export function showAdminPage() {
  const adminPage = document.getElementById("admin-page");
  if (!adminPage) return;

  // Hide every other top-level page so only the admin view is visible.
  document
    .querySelectorAll(
      "#welcome-page, #auth-page, #forgot-pw-page, #reset-pw-page, #select-lab-page, #dashboard-page, #lab-director-page"
    )
    .forEach((el) => el.classList.add("hidden"));
  adminPage.classList.remove("hidden");

  if (isAdminAuthenticated()) {
    showDashboard();
  } else {
    showLogin();
  }

  bindLogin();
  bindLogout();
  bindTabs();
}

function showLogin() {
  document.getElementById("admin-login-card")?.classList.remove("hidden");
  document.getElementById("admin-dashboard-card")?.classList.add("hidden");
  hideMessage("admin-login-error");
}

function showDashboard() {
  document.getElementById("admin-login-card")?.classList.add("hidden");
  document.getElementById("admin-dashboard-card")?.classList.remove("hidden");
  switchTab("requests");
}

function bindTabs() {
  const card = document.getElementById("admin-dashboard-card");
  if (!card || card.dataset.tabsBound === "1") return;
  card.dataset.tabsBound = "1";
  card.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
}

function switchTab(tab) {
  const tabs = {
    requests: {
      btn: "admin-tab-requests",
      panel: "admin-panel-requests",
      load: loadRequests,
    },
    labs: {
      btn: "admin-tab-labs",
      panel: "admin-panel-labs",
      load: loadLabs,
    },
  };
  Object.entries(tabs).forEach(([name, t]) => {
    const isActive = name === tab;
    document.getElementById(t.btn)?.classList.toggle("active", isActive);
    document.getElementById(t.panel)?.classList.toggle("hidden", !isActive);
  });
  hideMessage("admin-dashboard-error");
  hideMessage("admin-dashboard-success");
  tabs[tab]?.load();
}

function bindLogin() {
  const form = document.getElementById("admin-login-form");
  if (!form || form.dataset.bound === "1") return;
  form.dataset.bound = "1";

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideMessage("admin-login-error");

    const pwInput = document.getElementById("admin-password");
    const btn = document.getElementById("admin-login-btn");
    const password = pwInput?.value || "";
    if (!password) return;

    setLoading(btn, true);
    try {
      await adminLogin(password);
      pwInput.value = "";
      showDashboard();
    } catch (err) {
      showMessage("admin-login-error", err.message || "Login failed");
    } finally {
      setLoading(btn, false);
    }
  });
}

function bindLogout() {
  const btn = document.getElementById("admin-logout-btn");
  if (!btn || btn.dataset.bound === "1") return;
  btn.dataset.bound = "1";
  btn.addEventListener("click", () => {
    clearAdminToken();
    showLogin();
  });
}

async function loadRequests() {
  const listEl = document.getElementById("admin-requests-list");
  const emptyEl = document.getElementById("admin-requests-empty");
  if (!listEl) return;

  hideMessage("admin-dashboard-error");
  if (emptyEl) emptyEl.textContent = "Loading…";

  try {
    const requests = await fetchLabRequests("pending");
    renderRequests(requests);
  } catch (err) {
    if (err.message?.toLowerCase().includes("admin")) {
      // session expired
      clearAdminToken();
      showLogin();
      return;
    }
    showMessage("admin-dashboard-error", err.message || "Failed to load requests");
  }
}

function renderRequests(requests) {
  const listEl = document.getElementById("admin-requests-list");
  if (!listEl) return;
  listEl.innerHTML = "";

  if (!requests.length) {
    const p = document.createElement("p");
    p.id = "admin-requests-empty";
    p.className = "auth-subheading";
    p.textContent = "No pending lab requests.";
    listEl.appendChild(p);
    return;
  }

  for (const req of requests) {
    listEl.appendChild(buildRequestCard(req));
  }
}

function buildRequestCard(req) {
  const card = document.createElement("div");
  card.className = "auth-card";
  card.style.cssText =
    "padding:16px; text-align:left; max-width:none; width:auto; box-shadow:none; border:1px solid var(--border, #ddd);";

  const submitted = new Date(req.created_at).toLocaleString();

  card.innerHTML = `
    <div style="display:flex; justify-content:space-between; gap:16px; align-items:flex-start;">
      <div style="flex:1; min-width:0;">
        <h3 style="margin:0 0 4px 0; font-size:18px;">${escapeHtml(req.lab_name)}</h3>
        <p style="margin:0; opacity:0.75; font-size:13px;">Submitted ${escapeHtml(submitted)}</p>
      </div>
    </div>
    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:8px 16px; margin-top:12px; font-size:14px;">
      ${row("Coordinator", req.full_name)}
      ${row("Email", req.email)}
      ${row("Title", req.title)}
      ${row("University", req.university)}
      ${row("Department", req.department)}
      ${row("Research area", req.research_area)}
      ${row("Team size", req.team_size)}
      ${row("Website", req.website)}
    </div>
    ${req.notes ? `<div style="margin-top:12px;"><strong>Notes</strong><p style="margin:4px 0 0 0; white-space:pre-wrap;">${escapeHtml(req.notes)}</p></div>` : ""}
    <div style="display:flex; gap:8px; margin-top:16px;">
      <button class="auth-btn" data-action="approve" style="flex:1;">
        <span class="btn-text">Approve</span>
        <span class="btn-spinner hidden"></span>
      </button>
      <button class="auth-btn sso-btn" data-action="decline" style="flex:1;">
        <span class="btn-text">Decline</span>
        <span class="btn-spinner hidden"></span>
      </button>
    </div>
  `;

  card.querySelector('[data-action="approve"]').addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    setLoading(btn, true);
    try {
      await approveLabRequest(req.request_id);
      showMessage("admin-dashboard-success", `Approved "${req.lab_name}".`);
      await loadRequests();
    } catch (err) {
      showMessage("admin-dashboard-error", err.message || "Approve failed");
    } finally {
      setLoading(btn, false);
    }
  });

  card.querySelector('[data-action="decline"]').addEventListener("click", async (e) => {
    const reason = prompt(`Decline "${req.lab_name}"?\nOptional reason (will be stored):`);
    if (reason === null) return; // cancelled
    const btn = e.currentTarget;
    setLoading(btn, true);
    try {
      await declineLabRequest(req.request_id, reason.trim() || null);
      showMessage("admin-dashboard-success", `Declined "${req.lab_name}".`);
      await loadRequests();
    } catch (err) {
      showMessage("admin-dashboard-error", err.message || "Decline failed");
    } finally {
      setLoading(btn, false);
    }
  });

  return card;
}

async function loadLabs() {
  const listEl = document.getElementById("admin-labs-list");
  const emptyEl = document.getElementById("admin-labs-empty");
  if (!listEl) return;

  hideMessage("admin-dashboard-error");
  if (emptyEl) emptyEl.textContent = "Loading…";

  try {
    const labs = await fetchAllLabs();
    renderLabs(labs);
  } catch (err) {
    if (err.message?.toLowerCase().includes("admin")) {
      clearAdminToken();
      showLogin();
      return;
    }
    showMessage("admin-dashboard-error", err.message || "Failed to load labs");
  }
}

function renderLabs(labs) {
  const listEl = document.getElementById("admin-labs-list");
  if (!listEl) return;
  listEl.innerHTML = "";

  if (!labs.length) {
    const p = document.createElement("p");
    p.id = "admin-labs-empty";
    p.className = "auth-subheading";
    p.textContent = "No labs in the system.";
    listEl.appendChild(p);
    return;
  }

  for (const lab of labs) {
    listEl.appendChild(buildLabCard(lab));
  }
}

function buildLabCard(lab) {
  const card = document.createElement("div");
  card.className = "auth-card";
  card.style.cssText =
    "padding:16px; text-align:left; max-width:none; width:auto; box-shadow:none; border:1px solid var(--border, #ddd);";

  const created = new Date(lab.created_at).toLocaleString();

  card.innerHTML = `
    <div style="display:flex; justify-content:space-between; gap:16px; align-items:flex-start;">
      <div style="flex:1; min-width:0;">
        <h3 style="margin:0 0 4px 0; font-size:18px;">${escapeHtml(lab.name)}</h3>
        <p style="margin:0; opacity:0.75; font-size:13px;">Created ${escapeHtml(created)}</p>
      </div>
    </div>
    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:8px 16px; margin-top:12px; font-size:14px;">
      ${row("Coordinator", lab.director_name || "(none)")}
      ${row("Coordinator email", lab.director_email)}
      ${row("Members", String(lab.member_count))}
      ${row("Papers", String(lab.paper_count))}
    </div>
    <div style="display:flex; gap:8px; margin-top:16px;">
      <button class="auth-btn sso-btn" data-action="delete" style="flex:1;">
        <span class="btn-text">Delete lab</span>
        <span class="btn-spinner hidden"></span>
      </button>
    </div>
  `;

  card.querySelector('[data-action="delete"]').addEventListener("click", async (e) => {
    const typed = prompt(
      `This will permanently delete "${lab.name}" and ALL its data ` +
        `(${lab.paper_count} paper(s), ${lab.member_count} member(s), ` +
        `plus venues, invitations, assignments, reviews).\n\n` +
        `Type the lab name exactly to confirm:`
    );
    if (typed === null) return;
    if (typed.trim() !== lab.name) {
      showMessage("admin-dashboard-error", "Lab name did not match — deletion cancelled.");
      return;
    }
    const btn = e.currentTarget;
    setLoading(btn, true);
    try {
      await deleteLab(lab.lab_id);
      showMessage("admin-dashboard-success", `Deleted "${lab.name}".`);
      await loadLabs();
    } catch (err) {
      showMessage("admin-dashboard-error", err.message || "Delete failed");
    } finally {
      setLoading(btn, false);
    }
  });

  return card;
}

function row(label, value) {
  if (!value) return "";
  return `<div><div style="opacity:0.65; font-size:12px; text-transform:uppercase; letter-spacing:0.04em;">${escapeHtml(label)}</div><div>${escapeHtml(value)}</div></div>`;
}

function escapeHtml(s) {
  if (s == null) return "";
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showMessage(id, msg) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}
function hideMessage(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = "";
  el.classList.add("hidden");
}

function setLoading(btn, loading) {
  if (!btn) return;
  btn.disabled = loading;
  const text = btn.querySelector(".btn-text");
  const spinner = btn.querySelector(".btn-spinner");
  if (text) text.style.opacity = loading ? "0" : "1";
  if (spinner) spinner.classList.toggle("hidden", !loading);
}
