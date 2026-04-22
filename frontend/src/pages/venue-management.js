import { getVenues, createVenue, getLabVenueRequests, approveVenueRequest, rejectVenueRequest } from "../services/lab-api.js";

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
          Type: ${escapeHtml(r.type || "—")} ·
          Deadline: ${r.deadline ? new Date(r.deadline).toLocaleDateString() : "—"} ·
          AI Recommended: ${r.is_ai_recommended ? "Yes" : "No"}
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
