// ---------------------------------------------------------------------------
// author-venue.js — Author "Venues" tab on the researcher dashboard
//
// Read-only listing of the lab's known venues plus a modal that lets the
// author request a new venue be added (the request is approved by the lab
// director from venue-management.js).
// ---------------------------------------------------------------------------
import { getVenues, createVenueRequest } from "../services/lab-api.js";

let inited = false;

/**
 * Entry point invoked by the dashboard when the user navigates to the
 * Venues tab. Wires the static click handlers exactly once and then refreshes
 * the venue table for the active lab.
 *
 * @async
 * @returns {Promise<void>}
 */
export async function showAuthorVenues() {
  if (!inited) {
    wireHandlers();
    inited = true;
  }
  await refresh();
}

/**
 * Loads the current list of venues for the active lab and re-renders the
 * table. On failure (typically when no active lab is set) the table is
 * cleared so a previous lab's venues do not linger.
 *
 * @async
 * @returns {Promise<void>}
 */
async function refresh() {
  try {
    const venues = await getVenues();
    renderVenues(venues);
  } catch (err) {
    // Most common cause: user has no active lab and the backend rejects
    // the request. Render empty so a previous user's venues don't linger.
    console.error("[author-venue] refresh failed:", err);
    renderVenues([]);
  }
}

/**
 * Renders the venues into the dashboard venues table (#dash-vm-venues-tbody).
 *
 * Shows the empty-state element (#dash-vm-venues-empty) when the array is
 * empty. Each row escapes user-provided strings to prevent XSS and renders
 * the optional link as a target="_blank" anchor.
 *
 * @param {Array<Object>} venues - Venue objects with name, type, and link fields.
 * @returns {void}
 */
function renderVenues(venues) {
  const tbody = document.getElementById("dash-vm-venues-tbody");
  const empty = document.getElementById("dash-vm-venues-empty");
  if (!tbody) return;

  if (!venues?.length) {
    tbody.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }
  empty?.classList.add("hidden");

  tbody.innerHTML = venues
    .map(
      (v) => `
      <tr>
        <td>${escapeHtml(v.name)}</td>
        <td>${escapeHtml(v.type || "—")}</td>
        <td>${v.link ? `<a href="${escapeHtml(v.link)}" target="_blank" rel="noopener noreferrer" class="vm-venue-link">${escapeHtml(v.link)}</a>` : "—"}</td>
      </tr>`,
    )
    .join("");
}

/**
 * Attaches one-time click and submit listeners to the venues tab UI:
 *   - #dash-vm-new-btn opens the create-request modal.
 *   - Every [data-dash-vm-close] element closes the modal.
 *   - #dash-vm-create-form posts the request via createVenueRequest() and
 *     shows a transient success message on success.
 *
 * @returns {void}
 */
function wireHandlers() {
  document.getElementById("dash-vm-new-btn")?.addEventListener("click", () => {
    document.getElementById("dash-vm-modal-create")?.classList.remove("hidden");
  });

  document.querySelectorAll("[data-dash-vm-close]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      closeModal();
    });
  });

  const form = document.getElementById("dash-vm-create-form");
  const successMsg = document.getElementById("dash-vm-success-msg");
  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = form.querySelector(".dash-vm-submit");
    submitBtn.disabled = true;

    try {
      const name = document.getElementById("dash-vm-name").value.trim();
      const type = document.getElementById("dash-vm-type").value.trim() || null;
      const link = document.getElementById("dash-vm-link").value.trim() || null;
      await createVenueRequest({ name, type, link });
      form.reset();
      closeModal();
      if (successMsg) {
        successMsg.classList.remove("hidden");
        setTimeout(() => successMsg.classList.add("hidden"), 4000);
      }
    } catch (err) {
      alert(err.message);
    } finally {
      submitBtn.disabled = false;
    }
  });
}

/**
 * Hides the venue-request modal (#dash-vm-modal-create).
 *
 * @returns {void}
 */
function closeModal() {
  document.getElementById("dash-vm-modal-create")?.classList.add("hidden");
}

/**
 * Escapes an arbitrary string so it can be safely interpolated into innerHTML
 * by leveraging the browser's text-to-HTML encoding through a detached div.
 *
 * @param {*} str - Any value; null/undefined are coerced to an empty string.
 * @returns {string} HTML-escaped string.
 */
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}
