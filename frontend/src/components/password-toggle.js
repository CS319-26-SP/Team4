// ---------------------------------------------------------------------------
// password-toggle.js — Show/hide password fields
// ---------------------------------------------------------------------------

/** Attach toggle listeners to every .toggle-pw button */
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
