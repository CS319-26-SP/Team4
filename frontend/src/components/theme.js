// ---------------------------------------------------------------------------
// theme.js — Dark / Light mode + Colorblind mode
// ---------------------------------------------------------------------------

const STORAGE_KEY = "theme";
const COLORBLIND_KEY = "colorblind";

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

export function currentColorblind() {
  return document.documentElement.getAttribute("data-colorblind") === "true";
}

export function setColorblind(enabled) {
  if (enabled) {
    document.documentElement.setAttribute("data-colorblind", "true");
  } else {
    document.documentElement.removeAttribute("data-colorblind");
  }
  localStorage.setItem(COLORBLIND_KEY, enabled ? "true" : "false");
}

export function initColorblind() {
  if (localStorage.getItem(COLORBLIND_KEY) === "true") {
    setColorblind(true);
  }
}
