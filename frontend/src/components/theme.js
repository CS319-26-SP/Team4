// ---------------------------------------------------------------------------
// theme.js — Dark / Light mode + Colorblind mode
// ---------------------------------------------------------------------------

/**
 * localStorage key under which the user's preferred theme ("light" or "dark")
 * is persisted across page loads.
 *
 * @type {string}
 */
const STORAGE_KEY = "theme";

/**
 * Returns the per-user localStorage key used to persist the colorblind mode
 * preference. The key is namespaced by the stored user id so that different
 * accounts on the same browser each have an independent setting.
 *
 * @returns {string} The colorblind preference storage key for the current user.
 */
export function colorblindKey() {
  return "r2r_colorblind_" + (localStorage.getItem("r2r_user_id") || "anon");
}

// ── Theme ─────────────────────────────────────────────────────────────────

/**
 * Applies the specified theme by setting the data-theme attribute on the
 * document root, persisting the choice to localStorage, and updating all
 * theme-toggle icon pairs across the welcome, auth, dashboard, and lab-director
 * pages so the correct sun/moon icon is shown for the active mode.
 *
 * @param {"light"|"dark"} theme - The theme to apply.
 * @returns {void}
 */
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

/**
 * Returns the currently active theme name read from the document root's
 * data-theme attribute, defaulting to "light" if none is set.
 *
 * @returns {"light"|"dark"} The current theme.
 */
export function currentTheme() {
  return document.documentElement.getAttribute("data-theme") || "light";
}

/**
 * Toggles the active theme between "light" and "dark" by calling
 * {@link applyTheme} with the opposite of the current theme.
 *
 * @returns {void}
 */
export function toggleTheme() {
  applyTheme(currentTheme() === "dark" ? "light" : "dark");
}

/**
 * Initializes the theme on page load by restoring the persisted preference
 * from localStorage or falling back to the OS-level prefers-color-scheme
 * media query. Also binds click handlers to all theme-toggle buttons
 * (dashboard sidebar, welcome page, and auth page).
 *
 * @returns {void}
 */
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

/**
 * Restores the user's colorblind mode preference on page load by reading the
 * per-user key from localStorage (see {@link colorblindKey}) and applying the
 * saved mode as a data-colorblind attribute on document.body. Has no effect if
 * no preference has been saved or if the saved value is "none".
 *
 * @returns {void}
 */
export function initColorblind() {
  const saved = localStorage.getItem(colorblindKey());
  if (saved && saved !== "none") {
    document.body.setAttribute("data-colorblind", saved);
  }
}
