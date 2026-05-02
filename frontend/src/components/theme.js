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

  const sunIcon = document.getElementById("icon-sun");
  const moonIcon = document.getElementById("icon-moon");
  if (sunIcon && moonIcon) {
    sunIcon.classList.toggle("hidden", theme === "dark");
    moonIcon.classList.toggle("hidden", theme !== "dark");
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

  const btn = document.getElementById("theme-toggle");
  if (btn) btn.addEventListener("click", toggleTheme);
}

// ── Colorblind mode ───────────────────────────────────────────────────────

export function initColorblind() {
  const saved = localStorage.getItem(colorblindKey());
  if (saved && saved !== "none") {
    document.body.setAttribute("data-colorblind", saved);
  }
}
