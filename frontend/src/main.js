// ---------------------------------------------------------------------------
// main.js — Application entry point (thin orchestrator)
// ---------------------------------------------------------------------------

// Styles
import "./styles/base.css";
import "./styles/auth.css";
import "./styles/dashboard.css";
import "./styles/lab-director.css";
import "./styles/welcome.css";
import "./styles/email.css";

// Components
import { initTheme, initColorblind } from "./components/theme.js";
import { initPasswordToggles } from "./components/password-toggle.js";
import { hideMessages, showSuccess } from "./components/banner.js";
import { initLabSelector }     from "./components/lab-selector.js";
import { initWelcomePage }     from "./components/welcome.js";

// Pages
import { initLoginForm }              from "./pages/login.js";
import { initRegisterForm }           from "./pages/register.js";
import { showDashboard }              from "./pages/dashboard.js";
import { showLabDirectorDashboard }   from "./pages/lab-director-dashboard.js";
import { showSelectLabPage }          from "./pages/select-lab.js";
import { initVerifyEmailPage }        from "./pages/verify-email.js";
import { showAdminPage }              from "./pages/admin.js";
import { initForgotPasswordPage, initResetPasswordPage } from "./pages/forgot-password.js";
import { showCheckEmailScreen } from "./pages/check-email.js";

// Services
import { isAuthenticated, clearToken } from "./services/auth.js";
import {
  getCurrentUser,
  clearActiveLab,
  previewInvitation,
  joinLabByToken,
} from "./services/lab-api.js";

// ── Invite link landing ───────────────────────────────────────────────────
// If the URL carries ?join=<token>, park the token so the post-login flow
// can redeem it. The token survives a full page reload / login round-trip.
const urlJoinToken = new URL(window.location.href).searchParams.get("join");
if (urlJoinToken) {
  localStorage.setItem("pending_join_token", urlJoinToken);
  // Strip the param so we don't re-trigger on every reload.
  const clean = new URL(window.location.href);
  clean.searchParams.delete("join");
  window.history.replaceState({}, "", clean.toString());
}

// ── Bootstrap ──────────────────────────────────────────────────────────────
initTheme();
initColorblind();

const authPage       = document.getElementById("auth-page");
const welcomePage    = document.getElementById("welcome-page");
const forgotPwPage   = document.getElementById("forgot-pw-page");
const resetPwPage    = document.getElementById("reset-pw-page");

// ── Admin page (only reachable by typing /admin in the URL) ──────────────
if (window.location.pathname === "/admin") {
  // Hide loading screen immediately — admin page is its own minimal shell.
  document.getElementById("loading-screen")?.classList.add("done");
  showAdminPage();
  // Stop here — don't render the normal app shell
} else if (window.location.pathname === "/verify-email") {
// ── Email verification landing page ─────────────────────────────────────
  initVerifyEmailPage();
  // Stop here — don't render the normal app shell
} else {

// ── Award-worthy loading screen ──────────────────────────────────────────
(function initLoadingScreen() {
  const screen  = document.getElementById("loading-screen");
  if (!screen || !window.gsap) { screen?.classList.add("done"); return; }

  const content  = screen.querySelector(".ls-content");
  const logo     = screen.querySelector(".loading-logo");
  const tagline  = screen.querySelector(".ls-tagline");
  const progress = screen.querySelector(".ls-progress-bar");
  const curtainT = screen.querySelector(".ls-curtain-top");
  const curtainB = screen.querySelector(".ls-curtain-bottom");

  const tl = gsap.timeline();

  // 1. Content fade-in
  tl.to(content, { opacity: 1, duration: 0.01 })

  // 2. Logo: enter from slight below + blur + scale
    .from(logo, {
      y: 24, scale: 0.88, opacity: 0, duration: 1,
      ease: "expo.out",
      filter: "blur(12px)",
    })

  // 3. Tagline letter-by-letter feel via clip + fade
    .from(tagline, {
      opacity: 0, y: 10, duration: 0.55, ease: "power3.out",
    }, "-=0.5")

  // 4. Progress bar fills over ~2 seconds
    .to(progress, {
      width: "100%", duration: 2.2, ease: "power1.inOut",
    }, "-=0.3")

  // 5. Brief pause at 100%
    .to({}, { duration: 0.25 })

  // 6. Logo lift-off as curtains close in
    .to(logo, {
      y: -16, scale: 1.04, opacity: 0, duration: 0.55, ease: "power2.in",
    })
    .to(tagline, { opacity: 0, duration: 0.3 }, "<")
    .to(progress, { opacity: 0, duration: 0.3 }, "<")

  // 7. Curtains sweep in from top and bottom
    .to(curtainT, { translateY: "0%", duration: 0.55, ease: "power3.inOut" }, "-=0.2")
    .to(curtainB, { translateY: "0%", duration: 0.55, ease: "power3.inOut" }, "<")

  // 8. Done — hide
    .call(() => screen.classList.add("done"));
})();

initPasswordToggles();
initTabs();
initLabSelector();
initLoginForm(routePostAuth);
initRegisterForm((info = {}) => {
  if (info.mode === "coordinator") {
    showSuccess(
      info.detail ||
        "Lab request submitted. An administrator will review it shortly. " +
          "You'll receive a verification email once your request is approved."
    );
    switchTab("login");
  } else {
    showCheckEmailScreen(info.email || "");
  }
});

// If an invite token is parked but the user isn't authenticated yet, jump
// straight to the auth page so they can sign in and redeem it.
if (!isAuthenticated() && localStorage.getItem("pending_join_token")) {
  showInvitePendingHint();
}

if (isAuthenticated()) {
  if (welcomePage) welcomePage.classList.add("hidden");
  if (authPage) authPage.classList.add("hidden");
  resumeSession();
} else {
  const initHash = window.location.hash.replace(/^#\//, "");
  // Shared welcome → auth callback (used both on initial load and on direct #/login navigation)
  const showAuthPage = (mode) => {
    applyAuthMode(mode || "reviewer");
    history.pushState(null, "", "#/login");
    if (welcomePage) welcomePage.classList.add("hidden");
    if (authPage) authPage.classList.remove("hidden");
    if (window.gsap) {
      gsap.from(".auth-logo", { y: -20, opacity: 0, duration: 0.6, ease: "power3.out" });
      gsap.from(".auth-card",  { y: 40,  opacity: 0, duration: 0.8, ease: "power3.out", delay: 0.05 });
    }
  };

  const showWelcomePage = () => {
    authPage?.classList.add("hidden");
    forgotPwPage?.classList.add("hidden");
    resetPwPage?.classList.add("hidden");
    if (welcomePage) {
      history.replaceState(null, "", "#/welcome");
      welcomePage.classList.remove("hidden");
      if (window.gsap) gsap.set(".welcome-content, .bg-orb, .bg-noise", { clearProps: "all" });
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  };

  // ── Page show helpers ─────────────────────────────────────────────────────

  const _hideAll = () => {
    welcomePage?.classList.add("hidden");
    authPage?.classList.add("hidden");
    forgotPwPage?.classList.add("hidden");
    resetPwPage?.classList.add("hidden");
  };

  const showForgotPasswordPage = () => {
    _hideAll();
    forgotPwPage?.classList.remove("hidden");
    history.pushState(null, "", "#/forgot-password");
    if (window.gsap) {
      gsap.from("#forgot-pw-page .auth-card", { y: 30, opacity: 0, duration: 0.5, ease: "power3.out" });
    }
    initForgotPasswordPage({ onBack: () => { _hideAll(); authPage?.classList.remove("hidden"); switchTab("login"); } });
  };

  const showResetPasswordPage = (token) => {
    _hideAll();
    resetPwPage?.classList.remove("hidden");
    history.replaceState(null, "", `#/reset-password?token=${token}`);
    if (window.gsap) {
      gsap.from("#reset-pw-page .auth-card", { y: 30, opacity: 0, duration: 0.5, ease: "power3.out" });
    }
    initResetPasswordPage({
      token,
      onSuccess: () => { _hideAll(); authPage?.classList.remove("hidden"); switchTab("login"); },
    });
  };

  // ── Initial route ─────────────────────────────────────────────────────────

  // Check for reset-password token in hash: #/reset-password?token=xxx
  const resetMatch = window.location.hash.match(/reset-password\?token=([^&]+)/);

  if (resetMatch) {
    initWelcomePage(showAuthPage);
    showResetPasswordPage(decodeURIComponent(resetMatch[1]));
  } else if (initHash === "login" || initHash === "register") {
    if (welcomePage) welcomePage.classList.add("hidden");
    if (authPage) authPage.classList.remove("hidden");
    applyAuthMode("reviewer");
    switchTab(initHash);
    initWelcomePage(showAuthPage);
  } else if (initHash === "forgot-password") {
    initWelcomePage(showAuthPage);
    showForgotPasswordPage();
  } else {
    history.replaceState(null, "", "#/welcome");
    if (authPage) authPage.classList.add("hidden");
    initWelcomePage(showAuthPage);
  }

  // ── "Forgot Password?" link click ─────────────────────────────────────────
  authPage?.addEventListener("click", (e) => {
    if (e.target.closest("#auth-back-btn")) {
      showWelcomePage();
    } else if (e.target.closest(".forgot-link")) {
      e.preventDefault();
      showForgotPasswordPage();
    }
  });

  // ── Browser back/forward ───────────────────────────────────────────────────
  window.addEventListener("hashchange", () => {
    if (isAuthenticated()) return;
    const h = window.location.hash.replace(/^#\//, "");
    const rm = window.location.hash.match(/reset-password\?token=([^&]+)/);
    if (rm) {
      showResetPasswordPage(decodeURIComponent(rm[1]));
    } else if (h === "welcome" || h === "") {
      showWelcomePage();
    } else if (h === "login" || h === "register") {
      _hideAll();
      authPage?.classList.remove("hidden");
      switchTab(h);
    } else if (h === "forgot-password") {
      showForgotPasswordPage();
    }
  });
}

} // end verify-email else

function getAuthMode() {
  return authPage?.dataset.authMode || "reviewer";
}

function applyAuthMode(mode) {
  if (!authPage) return;
  authPage.dataset.authMode = mode;
  const tabRegister = document.getElementById("tab-register");
  if (tabRegister) {
    tabRegister.textContent = mode === "coordinator" ? "Register & Request Lab" : "Register";
  }
  switchTab("login");
}

// ── Tab switching ──────────────────────────────────────────────────────────
function initTabs() {
  const tabLogin    = document.getElementById("tab-login");
  const tabRegister = document.getElementById("tab-register");

  if (tabLogin)    tabLogin.addEventListener("click",    () => switchTab("login"));
  if (tabRegister) tabRegister.addEventListener("click", () => switchTab("register"));
}

function switchTab(tab) {
  history.replaceState(null, "", tab === "login" ? "#/login" : "#/register");
  const isLogin = tab === "login";
  const mode    = getAuthMode();

  document.getElementById("tab-login")?.classList.toggle("active", isLogin);
  document.getElementById("tab-register")?.classList.toggle("active", !isLogin);
  document.getElementById("login-form")?.classList.toggle("hidden", !isLogin);
  document.getElementById("register-form")?.classList.toggle("hidden", isLogin);
  authPage?.classList.toggle("register-active", !isLogin);

  const heading    = document.getElementById("auth-heading");
  const subheading = document.getElementById("auth-subheading");

  if (mode === "coordinator") {
    if (heading)    heading.textContent    = isLogin ? "Coordinator Sign In" : "Request a Lab";
    if (subheading) subheading.textContent = isLogin
      ? "Sign in to manage your lab."
      : "Register and submit a lab request for admin approval.";
  } else {
    if (heading)    heading.textContent    = isLogin ? "Welcome Back" : "Create Account";
    if (subheading) subheading.textContent = isLogin
      ? "Sign in to access your papers and reviews"
      : "Join R2R to submit and review papers";
  }

  hideMessages();
}

// ── Navigation ─────────────────────────────────────────────────────────────

/** Called after login/register — fetches /auth/me and routes. */
async function routePostAuth(user) {
  const authed = user ?? (await getCurrentUser().catch(() => null));
  if (!authed) return logout();

  // If the user arrived via an invite link, redeem the token before routing.
  const pendingToken = localStorage.getItem("pending_join_token");
  if (pendingToken) {
    localStorage.removeItem("pending_join_token");
    const ok = await tryRedeemInvite(pendingToken);
    if (ok) {
      // Refresh user so the new membership shows up in labs[].
      const refreshed = await getCurrentUser().catch(() => authed);
      return routePostAuth(refreshed);
    }
  }

  showSelectLabPage(authed, {
    onSelected: (lab) => goToDashboard(authed, lab),
    onNoLabs:   () => goToDashboard(authed, null),
    onLogout:   logout,
  });
}

async function tryRedeemInvite(token) {
  try {
    const info = await previewInvitation(token);
    if (!info.is_usable) {
      alert(`Invitation to ${info.lab_name} is no longer valid.`);
      return false;
    }
    const ok = confirm(`Join ${info.lab_name} (director: ${info.director_name})?`);
    if (!ok) return false;
    const result = await joinLabByToken(token);
    localStorage.setItem("active_lab_id", result.lab_id);
    localStorage.setItem("active_lab_name", result.lab_name);
    localStorage.setItem("active_lab_is_director", "0");
    return true;
  } catch (err) {
    alert(err.message || "Could not redeem invitation.");
    return false;
  }
}

/** Called on reload when a token already exists. */
async function resumeSession() {
  try {
    const user = await getCurrentUser();
    const activeId = localStorage.getItem("active_lab_id");
    const active = activeId && user.labs.find((l) => l.lab_id === activeId);
    if (active) {
      goToDashboard(user, active);
    } else {
      routePostAuth(user);
    }
  } catch {
    logout();
  }
}

function goToDashboard(user, activeLab) {
  document.getElementById("welcome-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");
  document.getElementById("select-lab-page")?.classList.add("hidden");

  const onLogout = logout;
  const onSwitchLab = () => {
    const labId = localStorage.getItem("active_lab_id");
    if (labId) {
      const lab = {
        lab_id: labId,
        name: localStorage.getItem("active_lab_name") || "Lab",
        is_director: localStorage.getItem("active_lab_is_director") === "1",
      };
      // Clear hash so the new dashboard initializes to its default section
      history.replaceState(null, "", "#/");
      goToDashboard(user, lab);
    } else {
      routePostAuth();
    }
  };

  const isDirectorHere = !!(activeLab && activeLab.is_director);
  if (isDirectorHere) {
    showLabDirectorDashboard(onLogout, onSwitchLab);
  } else {
    showDashboard(onLogout, onSwitchLab);
  }
}

async function showInvitePendingHint() {
  // Preview the lab name asynchronously so the hint can mention it; fall
  // back to generic text if the preview call fails.
  const token = localStorage.getItem("pending_join_token");
  let labName = "";
  try {
    const info = await previewInvitation(token);
    labName = info.lab_name;
  } catch {}
  const sub = document.getElementById("auth-subheading");
  if (sub) {
    sub.textContent = labName
      ? `Sign in or register to join ${labName}.`
      : "Sign in or register to accept your lab invitation.";
  }
  if (welcomePage) welcomePage.classList.add("hidden");
  if (authPage) authPage.classList.remove("hidden");
}

function logout() {
  clearToken();
  clearActiveLab();
  document.getElementById("dashboard-page")?.classList.add("hidden");
  document.getElementById("lab-director-page")?.classList.add("hidden");
  document.getElementById("select-lab-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");
  document.getElementById("login-form")?.reset();
  document.getElementById("register-form")?.reset();
  // Reset tab state first, then override URL to #/welcome (switchTab writes #/login)
  switchTab("login");
  history.replaceState(null, "", "#/welcome");
  if (welcomePage) {
    welcomePage.classList.remove("hidden");
    if (window.gsap) {
      gsap.set(".welcome-content, .bg-orb, .bg-noise", { clearProps: "all" });
    }
    window.scrollTo({ top: 0, behavior: "auto" });
    initWelcomePage((mode) => {
      applyAuthMode(mode || "reviewer");
      if (welcomePage) welcomePage.classList.add("hidden");
      if (authPage) authPage.classList.remove("hidden");
      if (window.gsap) {
        gsap.from(".auth-logo", { y: -20, opacity: 0, duration: 0.6, ease: "power3.out" });
        gsap.from(".auth-card",  { y: 40,  opacity: 0, duration: 0.8, ease: "power3.out", delay: 0.05 });
      }
    });
  }
}
