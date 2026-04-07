// ---------------------------------------------------------------------------
// theme.js — Dark / Light mode toggle
// ---------------------------------------------------------------------------

const STORAGE_KEY = "theme";

/** Apply theme to document and persist */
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

/** Get the current active theme */
export function currentTheme() {
  return document.documentElement.getAttribute("data-theme") || "light";
}

/** Toggle between light and dark */
export function toggleTheme() {
  applyTheme(currentTheme() === "dark" ? "light" : "dark");
}

/** Initialize theme from saved preference or OS setting */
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
