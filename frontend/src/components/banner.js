// ---------------------------------------------------------------------------
// banner.js — Error / Success message banners
// ---------------------------------------------------------------------------

const errorEl = () => document.getElementById("auth-error");
const successEl = () => document.getElementById("auth-success");

export function showError(msg) {
  const el = errorEl();
  if (el) {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
  const s = successEl();
  if (s) s.classList.add("hidden");
}

export function showSuccess(msg) {
  const el = successEl();
  if (el) {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
  const e = errorEl();
  if (e) e.classList.add("hidden");
}

export function hideMessages() {
  errorEl()?.classList.add("hidden");
  successEl()?.classList.add("hidden");
}
