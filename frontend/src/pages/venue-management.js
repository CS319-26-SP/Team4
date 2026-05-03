// ---------------------------------------------------------------------------
// venue-management.js — Lab director "Venues" tab
//
// Two responsibilities: render the lab's existing venues and handle the
// pending venue requests submitted by lab authors via author-venue.js.
// Director can create venues directly or approve/reject author requests.
// ---------------------------------------------------------------------------
import { getVenues, createVenue, getLabVenueRequests, approveVenueRequest, rejectVenueRequest } from "../services/lab-api.js";

let inited = false;

/**
 * Entry point for the director-facing Venues tab. Wires the static click
 * handlers exactly once and refreshes both the venues list and pending
 * requests list for the active lab.
 *
 * @async
 * @returns {Promise<void>}
 */
export async function showVenueManagement() {
  if (!inited) {
    wireHandlers();
    inited = true;
  }
  await refresh();
}

/**
 * Loads venues and pending venue requests in parallel and re-renders both
 * panels. Fetch failures for requests are swallowed so a missing endpoint
 * still allows the venues table to render.
 *
 * @async
 * @returns {Promise<void>}
 */
async function refresh() {
  try {
    const [venues, requests] = await Promise.all([
      getVenues(),
      getLabVenueRequests().catch(() => []),
    ]);
    renderVenues(venues);
    renderRequests(requests);
  } catch (err) {
    console.error("[venue-management] refresh failed:", err);
  }
}

/**
 * Renders the venues list into the director-facing table (#vm-venues-tbody).
 *
 * Toggles the empty-state element (#vm-venues-empty) when the array is empty
 * and HTML-escapes every user-supplied field to prevent XSS.
 *
 * @param {Array<Object>} venues - Venue rows with name, type, and link fields.
 * @returns {void}
 */
function renderVenues(venues) {
  const tbody = document.getElementById("vm-venues-tbody");
  const empty = document.getElementById("vm-venues-empty");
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
 * Renders the pending venue-request cards (#vm-requests-list).
 *
 * Hides the entire section (#vm-requests-section) when there are no pending
 * requests. Each card has Approve/Reject buttons that call the corresponding
 * lab-api endpoint and then trigger a full refresh on success. Errors are
 * surfaced via alert() and the button is re-enabled.
 *
 * @param {Array<Object>} requests - Pending venue requests with request_id,
 *   name, type, link, requester_name, and requester_email fields.
 * @returns {void}
 */
function renderRequests(requests) {
  const container = document.getElementById("vm-requests-list");
  const section = document.getElementById("vm-requests-section");
  if (!container || !section) return;

  if (!requests?.length) {
    section.classList.add("hidden");
    return;
  }
  section.classList.remove("hidden");

  container.innerHTML = requests.map((r) => `
    <div class="am-card" style="margin-bottom:12px;">
      <div class="am-card-main">
        <div class="am-card-top">
          <span class="am-card-title">${escapeHtml(r.name)}</span>
          <span class="am-status pending">Pending</span>
        </div>
        <div class="am-card-meta">
          Requested by ${escapeHtml(r.requester_name || r.requester_email || "—")} ·
          Type: ${escapeHtml(r.type || "—")}
          ${r.link ? ` · <a href="${escapeHtml(r.link)}" target="_blank" rel="noopener noreferrer" class="vm-venue-link">${escapeHtml(r.link)}</a>` : ""}
        </div>
      </div>
      <div class="am-card-actions" style="display:flex;gap:8px;">
        <button class="ld-btn vm-req-approve" data-id="${r.request_id}">Approve</button>
        <button class="ld-btn secondary vm-req-reject" data-id="${r.request_id}">Reject</button>
      </div>
    </div>`).join("");

  container.querySelectorAll(".vm-req-approve").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await approveVenueRequest(btn.dataset.id);
        await refresh();
      } catch (err) {
        alert(err.message || "Failed to approve.");
        btn.disabled = false;
      }
    });
  });

  container.querySelectorAll(".vm-req-reject").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await rejectVenueRequest(btn.dataset.id);
        await refresh();
      } catch (err) {
        alert(err.message || "Failed to reject.");
        btn.disabled = false;
      }
    });
  });
}

/**
 * Attaches one-time click and submit listeners for the venues tab:
 *   - #vm-new-btn opens the create-venue modal.
 *   - Every [data-vm-close] element closes the modal.
 *   - #vm-create-form posts a new venue via createVenue() and refreshes the
 *     table on success.
 *
 * @returns {void}
 */
function wireHandlers() {
  document.getElementById("vm-new-btn")?.addEventListener("click", () => {
    document.getElementById("vm-modal-create")?.classList.remove("hidden");
  });

  document.querySelectorAll("[data-vm-close]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      document.getElementById("vm-modal-create")?.classList.add("hidden");
    });
  });

  const form = document.getElementById("vm-create-form");
  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = form.querySelector(".lm-modal-submit");
    submitBtn.disabled = true;

    try {
      const name = document.getElementById("vm-name").value.trim();
      const type = document.getElementById("vm-type").value.trim() || null;
      const link = document.getElementById("vm-link").value.trim() || null;
      await createVenue({ name, type, link });
      form.reset();
      document.getElementById("vm-modal-create")?.classList.add("hidden");
      await refresh();
    } catch (err) {
      alert(err.message);
    } finally {
      submitBtn.disabled = false;
    }
  });
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}
