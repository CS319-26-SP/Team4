// ---------------------------------------------------------------------------
// password-toggle.js — Show/hide password fields
// ---------------------------------------------------------------------------

/**
 * Attaches click listeners to every element with the class "toggle-pw" in the
 * document. Each button must have a data-target attribute whose value is the id
 * of the associated password input. Clicking the button toggles the input
 * between type "password" and type "text", and swaps the visibility of the
 * .eye-open and .eye-closed SVG icons inside the button accordingly.
 *
 * @returns {void}
 */
export function initPasswordToggles() {
  document.querySelectorAll(".toggle-pw").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      const showing = input.type === "password";
      input.type = showing ? "text" : "password";
      btn.querySelector(".eye-open")?.classList.toggle("hidden", showing);
      btn.querySelector(".eye-closed")?.classList.toggle("hidden", !showing);
    });
  });
}
