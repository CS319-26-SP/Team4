// ---------------------------------------------------------------------------
// lab-selector.js — Update header + color theme when a lab is selected
// ---------------------------------------------------------------------------

/**
 * Static map of known lab keys to their display names and HSL hue values
 * used to derive the brand color palette for each lab.
 *
 * @type {Object.<string, {name: string, hue: number}>}
 */
const LABS = {
  "": { name: "R2R", hue: 220 }, // default blue
  bilsen: { name: "BILSEN Lab", hue: 220 }, // deep blue
  cs_ai: { name: "AI Lab", hue: 265 }, // purple
  cs_systems: { name: "Systems Lab", hue: 190 }, // teal / cyan
  cs_theory: { name: "Theory Lab", hue: 340 }, // rose / magenta
  ee_signals: { name: "Signals Lab", hue: 30 }, // amber / orange
  ee_comm: { name: "Comm. Lab", hue: 160 }, // emerald / green
  me_robotics: { name: "Robotics Lab", hue: 0 }, // red
  other: { name: "R2R", hue: 220 }, // default blue
};

/**
 * Applies a lab's color theme to the document root CSS custom properties,
 * computing light and dark variants of the brand palette from the given hue.
 * Also stores the hue on the root element so theme.js can reapply it after
 * a light/dark mode toggle.
 *
 * @param {number} hue - The HSL hue angle (0–360) representing the lab's brand color.
 * @returns {void}
 */
function applyLabTheme(hue) {
  const root = document.documentElement;
  const isDark = root.getAttribute("data-theme") === "dark";

  // Light-mode brand palette derived from hue
  root.style.setProperty("--brand-700", `hsl(${hue}, 72%, 40%)`);
  root.style.setProperty("--brand-600", `hsl(${hue}, 72%, ${isDark ? 58 : 36}%)`);
  root.style.setProperty("--brand-500", `hsl(${hue}, 72%, ${isDark ? 65 : 50}%)`);
  root.style.setProperty("--brand-400", `hsl(${hue}, 72%, ${isDark ? 72 : 60}%)`);
  root.style.setProperty("--brand-100", `hsl(${hue}, 60%, ${isDark ? 22 : 88}%)`);
  root.style.setProperty("--brand-50", `hsl(${hue}, 50%, ${isDark ? 14 : 95}%)`);

  // Focus ring + button glow
  root.style.setProperty(
    "--shadow-focus",
    `0 0 0 3px hsla(${hue}, 72%, 50%, ${isDark ? 0.25 : 0.15})`
  );

  // Store hue so theme.js can reapply after toggle
  root.dataset.labHue = hue;
}

/**
 * Binds change listeners to all lab selector dropdowns in the auth forms
 * (#login-lab and #reg-lab). When the user changes the selected lab, the
 * header logo text is updated with an animation, the brand color palette is
 * re-derived via {@link applyLabTheme}, and both dropdowns are kept in sync.
 * A MutationObserver is also attached so the palette is reapplied whenever
 * the data-theme attribute changes (light/dark toggle).
 *
 * @returns {void}
 */
export function initLabSelector() {
  const logoText = document.querySelector(".auth-logo-text");
  if (!logoText) return;

  const selects = document.querySelectorAll("#login-lab, #reg-lab");

  selects.forEach((sel) => {
    sel.addEventListener("change", () => {
      const lab = LABS[sel.value] ?? LABS[""];
      logoText.textContent = lab.name;
      logoText.classList.add("logo-pop");
      setTimeout(() => logoText.classList.remove("logo-pop"), 300);
      applyLabTheme(lab.hue);

      // Sync the other lab select so both dropdowns match
      selects.forEach((other) => {
        if (other !== sel) other.value = sel.value;
      });
    });
  });

  // Listen for theme toggles to reapply the hue-based palette
  const observer = new MutationObserver(() => {
    const hue = document.documentElement.dataset.labHue;
    if (hue != null) applyLabTheme(Number(hue));
  });
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
}
