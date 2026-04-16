import { getVenues, createVenue } from "../services/lab-api.js";

let inited = false;

export async function showVenueManagement() {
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
    console.error("[venue-management] refresh failed:", err);
  }
}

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
        <td>${v.deadline ? new Date(v.deadline).toLocaleDateString() : "—"}</td>
        <td>${v.is_ai_recommended ? "Yes" : "No"}</td>
      </tr>`,
    )
    .join("");
}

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
      const deadlineRaw = document.getElementById("vm-deadline").value;
      const deadline = deadlineRaw ? new Date(deadlineRaw).toISOString() : null;
      const is_ai_recommended = document.getElementById("vm-ai").checked;

      await createVenue({ name, type, deadline, is_ai_recommended });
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
