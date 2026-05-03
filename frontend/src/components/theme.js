// ---------------------------------------------------------------------------
// theme.js — Dark / Light mode + Colorblind mode
// ---------------------------------------------------------------------------

const STORAGE_KEY = "theme";
export function colorblindKey() {
  return "r2r_colorblind_" + (localStorage.getItem("r2r_user_id") || "anon");
}

// ── Theme ─────────────────────────────────────────────────────────────────

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem(STORAGE_KEY, theme);

  // Dashboard sidebar icons (legacy — kept for settings panel)
  const sunIcon = document.getElementById("icon-sun");
  const moonIcon = document.getElementById("icon-moon");
  if (sunIcon && moonIcon) {
    sunIcon.classList.toggle("hidden", theme === "dark");
    moonIcon.classList.toggle("hidden", theme !== "dark");
  }

  // Regular dashboard topbar toggle icons
  const dashSun = document.getElementById("dash-icon-sun");
  const dashMoon = document.getElementById("dash-icon-moon");
  if (dashSun && dashMoon) {
    dashSun.classList.toggle("hidden", theme === "dark");
    dashMoon.classList.toggle("hidden", theme !== "dark");
  }

  // Lab director topbar toggle icons
  const ldSun = document.getElementById("ld-icon-sun");
  const ldMoon = document.getElementById("ld-icon-moon");
  if (ldSun && ldMoon) {
    ldSun.classList.toggle("hidden", theme === "dark");
    ldMoon.classList.toggle("hidden", theme !== "dark");
  }

  // Welcome page toggle icons (sun shown in dark mode to offer switching to light)
  const wtSun = document.getElementById("wt-icon-sun");
  const wtMoon = document.getElementById("wt-icon-moon");
  if (wtSun && wtMoon) {
    wtSun.classList.toggle("hidden", theme === "light");
    wtMoon.classList.toggle("hidden", theme === "dark");
  }

  // Auth page toggle icons
  const atSun = document.getElementById("at-icon-sun");
  const atMoon = document.getElementById("at-icon-moon");
  if (atSun && atMoon) {
    atSun.classList.toggle("hidden", theme === "light");
    atMoon.classList.toggle("hidden", theme === "dark");
  }
}

export function currentTheme() {
  return document.documentElement.getAttribute("data-theme") || "light";
}

export function toggleTheme() {
  applyTheme(currentTheme() === "dark" ? "light" : "dark");
}

export function initTheme() {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved) {
    applyTheme(saved);
  } else if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
    applyTheme("dark");
  }

  // Dashboard sidebar toggle
  const btn = document.getElementById("theme-toggle");
  if (btn) btn.addEventListener("click", toggleTheme);

  // Welcome page toggle
  const wtBtn = document.getElementById("welcome-theme-toggle");
  if (wtBtn) wtBtn.addEventListener("click", toggleTheme);

  // Auth page toggle
  const atBtn = document.getElementById("auth-theme-toggle");
  if (atBtn) atBtn.addEventListener("click", toggleTheme);
}

// ── Colorblind mode ───────────────────────────────────────────────────────

export function initColorblind() {
  const saved = localStorage.getItem(colorblindKey());
  if (saved && saved !== "none") {
    document.body.setAttribute("data-colorblind", saved);
  }
}
