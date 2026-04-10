// ---------------------------------------------------------------------------
// dashboard.js — Post-login dashboard controller
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import { clearToken } from "../services/auth.js";

/**
 * Load user profile and show dashboard.
 * @param {Function} onLogout  callback when user signs out
 */
export async function showDashboard(onLogout) {
  try {
    const user = await apiRequest("/auth/me");
    const displayName = user.full_name || user.email;

    document.getElementById("dash-user-name").textContent = displayName;
    document.getElementById("dash-user-role").textContent  = user.role.replace("_", " ");
    document.getElementById("dash-greeting").textContent   = displayName.split(" ")[0];

    document.getElementById("auth-page").classList.add("hidden");
    document.getElementById("dashboard-page").classList.remove("hidden");
  } catch {
    // Token expired/invalid — stay on auth page
    clearToken();
    return;
  }

  // Wire up logout button
  const logoutBtn = document.getElementById("logout-btn");
  if (logoutBtn) {
    // Remove old listeners by cloning
    const newBtn = logoutBtn.cloneNode(true);
    logoutBtn.parentNode.replaceChild(newBtn, logoutBtn);

    newBtn.addEventListener("click", () => {
      clearToken();
      document.getElementById("auth-page").classList.remove("hidden");
      document.getElementById("dashboard-page").classList.add("hidden");
      if (window.gsap) {
        gsap.from(".auth-logo", { y: -20, opacity: 0, duration: 0.6, ease: "power3.out" });
        gsap.from(".auth-card",  { y: 40,  opacity: 0, duration: 0.8, ease: "power3.out", delay: 0.05 });
      }
      if (onLogout) onLogout();
    });
  }
}
