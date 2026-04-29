// ---------------------------------------------------------------------------
// lab-management.js — Lab Management section controller (coordinator only)
//
// Rendered inside the Lab Director dashboard as one of its sections. Owns
// the stats grid, members table (with remove), and invitations list (with
// create / copy / revoke). Backed by the lab-api mock layer for now.
// ---------------------------------------------------------------------------
import {
  getCurrentLab,
  getLabMembers,
  removeLabMember,
  getLabStats,
  getInvitations,
  createInvitation,
  revokeInvitation,
} from "../services/lab-api.js";

let inited = false;

/**
 * Called by lab-director-dashboard.js every time the Lab Management section
 * becomes visible. First call wires event listeners; subsequent calls just
 * refresh data.
 */
export async function showLabManagement(subSection) {
  if (!inited) {
    wireStaticHandlers();
    inited = true;
  }
  if (subSection === "lab-members") {
    await refreshMembers();
  } else if (subSection === "lab-settings") {
    await refreshSettings();
  } else {
    await refresh();
  }
}

async function refresh() {
  try {
    const [stats, membersRes, invitesRes] = await Promise.all([
      getLabStats(),
      getLabMembers(),
      getInvitations(),
    ]);
    renderStats(stats);
    renderMembers(membersRes.members);
    renderInvites(invitesRes.invitations);
  } catch (err) {
    console.error("[lab-management] refresh failed:", err);
  }
}

async function refreshMembers() {
  try {
    const membersRes = await getLabMembers();
    renderMembers(membersRes.members);
  } catch (err) {
    console.error("[lab-management] refreshMembers failed:", err);
  }
}

async function refreshSettings() {
  try {
    const [stats, invitesRes] = await Promise.all([
      getLabStats(),
      getInvitations(),
    ]);
    renderStats(stats);
    renderInvites(invitesRes.invitations);
  } catch (err) {
    console.error("[lab-management] refreshSettings failed:", err);
  }
}

// ── Stats ─────────────────────────────────────────────────────────────────

function renderStats(stats) {
  setText("lm-stat-members", stats.member_count ?? 0);
  setText("lm-stat-invites", stats.active_invitations ?? 0);
  setText("lm-stat-papers",  stats.total_papers ?? 0);
  setText("lm-stat-reviews", stats.pending_reviews ?? 0);
}

// ── Members table ─────────────────────────────────────────────────────────

function _workloadLabel(workload) {
  const wl = workload ?? 0;
  return `<span style="font-size:0.82rem;color:#64748b;white-space:nowrap;">currently working on ${wl} paper${wl !== 1 ? "s" : ""}</span>`;
}

function renderMembers(members) {
  const tbody = document.getElementById("lm-members-tbody");
  const empty = document.getElementById("lm-members-empty");
  if (!tbody) return;

  if (!members?.length) {
    tbody.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }
  empty?.classList.add("hidden");

  tbody.innerHTML = members
    .map(
      (m) => `
      <tr data-member-id="${escapeHtml(m.user_id)}">
        <td>${escapeHtml(m.full_name ?? "")}${m.is_director ? ' <span class="lm-badge">Director</span>' : m.member_type === "guest" ? ' <span class="lm-badge guest">Guest</span>' : ""}</td>
        <td>${escapeHtml(m.email)}</td>
        <td>${m.is_director ? "Director" : m.member_type === "guest" ? "Guest" : "Member"}</td>
        <td>${formatDate(m.joined_at)}</td>
        <td>${_workloadLabel(m.current_workload)}</td>
        <td style="text-align:right;">
          ${
            m.is_director
              ? '<span class="lm-muted">—</span>'
              : `<button class="ld-btn secondary lm-remove-btn" type="button" data-remove-id="${escapeHtml(m.user_id)}" data-remove-name="${escapeHtml(m.full_name ?? "")}">Remove</button>`
          }
        </td>
      </tr>`,
    )
    .join("");

  tbody.querySelectorAll(".lm-remove-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.removeId;
      const name = btn.dataset.removeName;
      if (!confirm(`Remove ${name} from the lab?`)) return;
      btn.disabled = true;
      try {
        await removeLabMember(id);
        await refresh();
      } catch (err) {
        alert(err.message);
        btn.disabled = false;
      }
    });
  });
}

// ── Invitations list ──────────────────────────────────────────────────────

function renderInvites(invites) {
  const list = document.getElementById("lm-invites-list");
  const empty = document.getElementById("lm-invites-empty");
  if (!list) return;

  if (!invites?.length) {
    list.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }
  empty?.classList.add("hidden");

  list.innerHTML = invites
    .map((inv) => {
      const state = !inv.is_usable
        ? inv.revoked
          ? "Revoked"
          : "Expired"
        : "Active";
      const stateClass = !inv.is_usable ? "inactive" : "active";
      const uses = inv.max_uses != null ? `${inv.uses_count}/${inv.max_uses}` : `${inv.uses_count}`;
      const expires = inv.expires_at ? formatDate(inv.expires_at) : "Never";
      return `
        <div class="lm-invite-row">
          <div class="lm-invite-main">
            <div class="lm-invite-top">
              <code class="lm-code">${escapeHtml(inv.code)}</code>
              <span class="lm-invite-state ${stateClass}">${state}</span>
              <span class="lm-invite-type ${inv.member_type === "guest" ? "guest" : "member"}">${inv.member_type === "guest" ? "Guest" : "Member"}</span>
            </div>
            <div class="lm-invite-meta">
              Uses: ${uses} · Expires: ${expires} · Created ${formatDate(inv.created_at)}
            </div>
            <div class="lm-invite-url">${escapeHtml(inv.invite_url)}</div>
          </div>
          <div class="lm-invite-actions">
            <button class="ld-btn secondary" type="button" data-copy-text="${escapeHtml(inv.invite_url)}">Copy link</button>
            <button class="ld-btn secondary" type="button" data-copy-text="${escapeHtml(inv.code)}">Copy code</button>
            ${
              inv.is_usable
                ? `<button class="ld-btn secondary lm-revoke-btn" type="button" data-revoke-id="${escapeHtml(inv.id)}">Revoke</button>`
                : ""
            }
          </div>
        </div>`;
    })
    .join("");

  list.querySelectorAll("[data-copy-text]").forEach((btn) => {
    btn.addEventListener("click", () => copyToClipboard(btn.dataset.copyText, btn));
  });
  list.querySelectorAll(".lm-revoke-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Revoke this invitation? Anyone still holding the code or link won't be able to use it.")) return;
      btn.disabled = true;
      try {
        await revokeInvitation(btn.dataset.revokeId);
        await refresh();
      } catch (err) {
        alert(err.message);
        btn.disabled = false;
      }
    });
  });
}

// ── Modal wiring ──────────────────────────────────────────────────────────

function wireStaticHandlers() {
  const newBtn = document.getElementById("lm-new-invite-btn");
  newBtn?.addEventListener("click", () => {
    // Reset type toggle to "member" on each open
    document.querySelectorAll("#lm-member-type-toggle .lm-type-opt").forEach((b) => {
      b.classList.toggle("active", b.dataset.value === "member");
    });
    document.getElementById("lm-member-type").value = "member";
    openModal("lm-modal-create");
  });

  document.getElementById("lm-member-type-toggle")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".lm-type-opt");
    if (!btn) return;
    document.querySelectorAll("#lm-member-type-toggle .lm-type-opt").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("lm-member-type").value = btn.dataset.value;
  });

  document.querySelectorAll("[data-lm-close]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      const modal = el.closest(".lm-modal");
      modal?.classList.add("hidden");
    });
  });

  document.querySelectorAll("[data-lm-copy]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.lmCopy);
      if (!target) return;
      const text = target.value ?? target.textContent ?? "";
      copyToClipboard(text, btn);
    });
  });

  const createForm = document.getElementById("lm-create-form");
  createForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const maxUsesRaw = document.getElementById("lm-max-uses").value.trim();
    const expiresRaw = document.getElementById("lm-expires").value.trim();
    const max_uses = maxUsesRaw ? Number(maxUsesRaw) : null;
    const expires_in_days = expiresRaw ? Number(expiresRaw) : null;
    const member_type = document.getElementById("lm-member-type")?.value || "member";

    const submitBtn = createForm.querySelector(".lm-modal-submit");
    submitBtn.disabled = true;

    try {
      const inv = await createInvitation({ max_uses, expires_in_days, member_type });
      createForm.reset();
      closeModal("lm-modal-create");
      showCreatedModal(inv);
      await refresh();
    } catch (err) {
      alert(err.message);
    } finally {
      submitBtn.disabled = false;
    }
  });
}

function showCreatedModal(inv) {
  const codeEl = document.getElementById("lm-created-code");
  const urlEl = document.getElementById("lm-created-url");
  if (codeEl) codeEl.textContent = inv.code;
  if (urlEl) urlEl.value = inv.invite_url;
  openModal("lm-modal-created");
}

function openModal(id) {
  document.getElementById(id)?.classList.remove("hidden");
}
function closeModal(id) {
  document.getElementById(id)?.classList.add("hidden");
}

// ── Utils ─────────────────────────────────────────────────────────────────

function copyToClipboard(text, btn) {
  if (!text) return;
  navigator.clipboard?.writeText(text).then(() => {
    if (!btn) return;
    const original = btn.textContent;
    btn.textContent = "Copied!";
    setTimeout(() => { btn.textContent = original; }, 1200);
  });
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = String(text);
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
