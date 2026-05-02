// ---------------------------------------------------------------------------
// select-lab.js — Post-login lab picker
//
// Renders the user's labs[] list as clickable cards. Writes the chosen lab
// to localStorage (active_lab_id) and then routes to the appropriate
// dashboard. Handles three cases by itself:
//   0 labs  → caller should route to "Join a lab" flow (not handled here).
//   1 lab   → auto-select and route immediately.
//   2+ labs → render the picker.
// ---------------------------------------------------------------------------
import { clearToken } from "../services/auth.js";
import { clearActiveLab } from "../services/lab-api.js";

/**
 * @param {object}   user        — user object from getCurrentUser()
 * @param {Function} onSelected  — called with the chosen lab row
 * @param {Function} onNoLabs    — called when user has 0 labs
 * @param {Function} onLogout    — called when user signs out from this screen
 */
export function showSelectLabPage(user, { onSelected, onNoLabs, onLogout }) {
  const page = document.getElementById("select-lab-page");
  if (!page) return;

  // Hide other top-level pages
  document.getElementById("welcome-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");
  document.getElementById("dashboard-page")?.classList.add("hidden");
  document.getElementById("lab-director-page")?.classList.add("hidden");

  const labs = user?.labs ?? [];

  if (labs.length === 0) {
    page.classList.add("hidden");
    onNoLabs?.();
    return;
  }

  if (labs.length === 1) {
    page.classList.add("hidden");
    pick(labs[0], onSelected);
    return;
  }

  // 2+ labs → render picker
  const list = document.getElementById("select-lab-list");
  const subheading = document.getElementById("select-lab-subheading");
  if (subheading) {
    subheading.textContent = `Welcome back, ${user.full_name}. Pick a lab to continue.`;
  }
  if (list) {
    list.innerHTML = "";
    labs.forEach((lab) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "lab-card";
      card.innerHTML = `
        <div class="lab-card-body">
          <div class="lab-card-name">${escapeHtml(lab.name)}</div>
          <div class="lab-card-meta">
            ${lab.is_director ? '<span class="lab-card-badge">Director</span>' : lab.member_type === "guest" ? '<span class="lab-card-badge guest">Guest</span>' : '<span class="lab-card-badge muted">Member</span>'}
            <span class="lab-card-date">Joined ${formatDate(lab.joined_at)}</span>
          </div>
        </div>
        <svg class="lab-card-arrow" xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M5 12h14M13 5l7 7-7 7"/>
        </svg>
      `;
      card.addEventListener("click", () => pick(lab, onSelected));
      list.appendChild(card);
    });
  }

  const logoutBtn = document.getElementById("select-lab-logout");
  if (logoutBtn) {
    logoutBtn.onclick = () => {
      clearToken();
      clearActiveLab();
      onLogout?.();
    };
  }

  page.classList.remove("hidden");
  if (window.gsap) {
    window.gsap.from(".select-lab-card", { y: 40, opacity: 0, duration: 0.6, ease: "power3.out" });
    window.gsap.from(".lab-card", {
      y: 20,
      opacity: 0,
      duration: 0.4,
      stagger: 0.08,
      delay: 0.2,
      ease: "power3.out",
    });
  }
}

function pick(lab, onSelected) {
  localStorage.setItem("active_lab_id", lab.lab_id);
  localStorage.setItem("active_lab_name", lab.name);
  localStorage.setItem("active_lab_is_director", lab.is_director ? "1" : "0");
  localStorage.setItem("active_lab_member_type", lab.member_type || "member");
  onSelected?.(lab);
}

function escapeHtml(s) {
  return String(s).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
}

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
