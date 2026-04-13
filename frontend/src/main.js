// ---------------------------------------------------------------------------
// main.js — Application entry point (thin orchestrator)
// ---------------------------------------------------------------------------

// Styles
import "./styles/base.css";
import "./styles/auth.css";
import "./styles/dashboard.css";
import "./styles/lab-director.css";
import "./styles/welcome.css";

// Components
import { initTheme }           from "./components/theme.js";
import { initPasswordToggles } from "./components/password-toggle.js";
import { hideMessages }        from "./components/banner.js";
import { initLabSelector }     from "./components/lab-selector.js";
import { initWelcomePage }     from "./components/welcome.js";

// Pages
import { initLoginForm }           from "./pages/login.js";
import { initRegisterForm }        from "./pages/register.js";
import { showDashboard }           from "./pages/dashboard.js";
import { showLabDirectorDashboard } from "./pages/lab-director-dashboard.js";

// Services
import { isAuthenticated } from "./services/auth.js";

// ── Bootstrap ──────────────────────────────────────────────────────────────
initTheme();
initPasswordToggles();
initTabs();
initLabSelector();
initLoginForm(goToDashboard);
initRegisterForm(goToDashboard);

// Auto-login if token exists
const authPage    = document.getElementById("auth-page");
const welcomePage = document.getElementById("welcome-page");

if (isAuthenticated()) {
  if (welcomePage) welcomePage.classList.add("hidden");
  if (authPage) authPage.classList.add("hidden");
  goToDashboard();
} else {
  // Show welcome page, hide auth page
  if (authPage) authPage.classList.add("hidden");
  initWelcomePage((mode) => {
    applyAuthMode(mode || "reviewer");
    if (welcomePage) welcomePage.classList.add("hidden");
    if (authPage) authPage.classList.remove("hidden");
    if (window.gsap) {
      gsap.from(".auth-logo", { y: -20, opacity: 0, duration: 0.6, ease: "power3.out" });
      gsap.from(".auth-card",  { y: 40,  opacity: 0, duration: 0.8, ease: "power3.out", delay: 0.05 });
    }
  });
  // Back button on auth page → return to welcome
  document.getElementById("auth-back-btn")?.addEventListener("click", () => {
    if (authPage) authPage.classList.add("hidden");
    if (welcomePage) {
      welcomePage.classList.remove("hidden");
      // The transitionToAuth() animation left inline opacity/transform on
      // the welcome content — clear them so the page is visible again.
      if (window.gsap) {
        gsap.set(".welcome-content, .bg-orb, .bg-noise", { clearProps: "all" });
      }
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  });
}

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
      : "Join Bilsen to submit and review papers";
  }

  hideMessages();
}

// ── Navigation ─────────────────────────────────────────────────────────────
function goToDashboard() {
  // Hide welcome & auth pages
  document.getElementById("welcome-page")?.classList.add("hidden");
  document.getElementById("auth-page")?.classList.add("hidden");

  const onLogout = () => {
    // On logout callback — reset forms and show auth page
    document.getElementById("login-form")?.reset();
    document.getElementById("register-form")?.reset();
    const logo = document.querySelector(".auth-logo-text");
    if (logo) logo.textContent = "Bilsen";
    switchTab("login");
  };

  // Pick dashboard based on the "Login As" selection on the login form.
  // Once the backend exposes a canonical role per user, we can switch this
  // to read from /auth/me instead.
  const uiRole = localStorage.getItem("ui_role");
  if (uiRole === "lab_coordinator") {
    showLabDirectorDashboard(onLogout);
  } else {
    showDashboard(onLogout);
  }
}
