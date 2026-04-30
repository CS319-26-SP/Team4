import { getVenues, createVenueRequest } from "../services/lab-api.js";

let inited = false;

export async function showAuthorVenues() {
  if (!inited) {
    wireHandlers();
    inited = true;
  }
  await refresh();
}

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
        <td>${v.deadline ? new Date(v.deadline).toLocaleDateString() : "—"}</td>
        <td>${v.is_ai_recommended ? "Yes" : "No"}</td>
      </tr>`,
    )
    .join("");
}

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
      const deadlineRaw = document.getElementById("dash-vm-deadline").value;
      const deadline = deadlineRaw ? new Date(deadlineRaw).toISOString() : null;
      const is_ai_recommended = document.getElementById("dash-vm-ai").checked;

      await createVenueRequest({ name, type, deadline, is_ai_recommended });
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

function closeModal() {
  document.getElementById("dash-vm-modal-create")?.classList.add("hidden");
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}
