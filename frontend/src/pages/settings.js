import { apiRequest } from "../services/api.js";
import { clearToken } from "../services/auth.js";
import { leaveLab } from "../services/lab-api.js";
import { currentTheme, toggleTheme, colorblindKey } from "../components/theme.js";

export async function initSettings() {
  let user;
  try {
    user = await apiRequest("/auth/me");
  } catch {
    return;
  }

  wireAppearance();

  const nameInput = document.getElementById("settings-full-name");
  const bilkentInput = document.getElementById("settings-bilkent-id");
  if (nameInput) nameInput.value = user.full_name || "";
  if (bilkentInput) bilkentInput.value = user.bilkent_id || "";

  setText("settings-info-email", user.email || "—");
  setText("settings-info-bilkent", user.bilkent_id || "—");
  setText(
    "settings-info-since",
    user.created_at ? new Date(user.created_at).toLocaleDateString() : "—"
  );

  renderLabs(user.labs || []);
  wireProfileForm(user);
  wirePasswordForm();
  wireDeleteAccount();
}

// ── Appearance ────────────────────────────────────────────────────────────

function _applyColorBlind(mode) {
  document.body.removeAttribute("data-colorblind");
  if (mode && mode !== "none") document.body.setAttribute("data-colorblind", mode);
}

function wireAppearance() {
  const themeCheck = document.getElementById("settings-theme-check");

  if (themeCheck) {
    themeCheck.checked = currentTheme() === "dark";
    // Clone to clear any previous listener
    const clone = themeCheck.cloneNode(true);
    themeCheck.parentNode.replaceChild(clone, themeCheck);
    clone.addEventListener("change", () => {
      toggleTheme();
      // Sync the sidebar dash icon if present
      syncDashThemeIcons();
    });
  }

  const cbSelect = document.getElementById("settings-colorblind-select");
  if (cbSelect) {
    cbSelect.value = localStorage.getItem(colorblindKey()) || "none";
    const clone = cbSelect.cloneNode(true);
    cbSelect.parentNode.replaceChild(clone, cbSelect);
    clone.value = localStorage.getItem(colorblindKey()) || "none";
    clone.addEventListener("change", () => {
      const val = clone.value;
      localStorage.setItem(colorblindKey(), val);
      _applyColorBlind(val);
    });
  }
}

function syncDashThemeIcons() {
  const isDark = currentTheme() === "dark";
  document.getElementById("dash-icon-sun")?.classList.toggle("hidden", isDark);
  document.getElementById("dash-icon-moon")?.classList.toggle("hidden", !isDark);
}

// ── Profile ───────────────────────────────────────────────────────────────

function wireProfileForm(user) {
  const form = document.getElementById("settings-profile-form");
  if (!form) return;
  const clone = form.cloneNode(true);
  form.parentNode.replaceChild(clone, form);

  clone.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById("settings-profile-msg");
    const btn = clone.querySelector("button[type='submit']");
    const fullName = document.getElementById("settings-full-name")?.value ?? "";
    const bilkentId = document.getElementById("settings-bilkent-id")?.value ?? "";

    btn.disabled = true;
    clearMsg(msgEl);
    try {
      await apiRequest("/auth/users/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName, bilkent_id: bilkentId }),
      });
      showMsg(msgEl, "Profile updated successfully.", true);

      // Update account info display
      setText("settings-info-bilkent", bilkentId || "—");

      // Update topbar / avatar with new name immediately
      const displayName = fullName || user.email;
      setText("dash-user-name", displayName);
      setText("dash-greeting", displayName.split(" ")[0]);
      setText("dash-avatar", initials(displayName));
    } catch (err) {
      showMsg(msgEl, err.message || "Failed to update profile.", false);
    } finally {
      btn.disabled = false;
    }
  });
}

// ── Lab memberships ───────────────────────────────────────────────────────

function renderLabs(labs) {
  const list = document.getElementById("settings-labs-list");
  if (!list) return;

  if (!labs.length) {
    list.innerHTML = '<span class="settings-info-label">No labs joined yet.</span>';
    return;
  }

  const activeLabId = localStorage.getItem("active_lab_id");

  list.innerHTML = labs
    .map((lab) => {
      const role = lab.is_director ? "Coordinator" : "Member";
      const isActive = lab.lab_id === activeLabId;
      const leaveBtn = lab.is_director
        ? `<span class="settings-lab-role settings-lab-role-dir">Coordinator</span>`
        : `<button class="settings-lab-leave-btn ld-btn secondary" data-lab-id="${escapeHtml(lab.lab_id)}" data-lab-name="${escapeHtml(lab.name)}">Leave</button>`;
      return `
        <div class="settings-lab-row" data-lab-id="${escapeHtml(lab.lab_id)}">
          <div class="settings-lab-info">
            <span class="settings-lab-name">${escapeHtml(lab.name)}</span>
            <span class="settings-lab-meta">${role}${isActive ? " · active" : ""}</span>
          </div>
          ${leaveBtn}
        </div>`;
    })
    .join("");

  list.querySelectorAll(".settings-lab-leave-btn").forEach((btn) => {
    btn.addEventListener("click", () => confirmLeaveLab(btn.dataset.labId, btn.dataset.labName));
  });
}

async function confirmLeaveLab(labId, labName) {
  if (
    !confirm(
      `Leave "${labName}"?\n\nYou will lose access to all its papers and reviews. You can rejoin later with an invitation code.`
    )
  )
    return;

  const activeLabId = localStorage.getItem("active_lab_id");
  const row = document.querySelector(`.settings-lab-row[data-lab-id="${labId}"]`);
  const btn = row?.querySelector(".settings-lab-leave-btn");
  if (btn) btn.disabled = true;

  try {
    await leaveLab(labId);
    row?.remove();

    if (labId === activeLabId) {
      // Left the active lab — clear state and reload to force re-selection
      localStorage.removeItem("active_lab_id");
      localStorage.removeItem("active_lab_name");
      localStorage.removeItem("active_lab_is_director");
      localStorage.removeItem("active_lab_member_type");
      setTimeout(() => location.reload(), 600);
    }
  } catch (err) {
    alert(err.message || "Failed to leave lab.");
    if (btn) btn.disabled = false;
  }
}

// ── Password ──────────────────────────────────────────────────────────────

function wirePasswordForm() {
  const form = document.getElementById("settings-password-form");
  if (!form) return;
  const clone = form.cloneNode(true);
  form.parentNode.replaceChild(clone, form);

  clone.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById("settings-password-msg");
    const btn = clone.querySelector("button[type='submit']");
    const current = document.getElementById("settings-pw-current")?.value ?? "";
    const next = document.getElementById("settings-pw-new")?.value ?? "";
    const confirm = document.getElementById("settings-pw-confirm")?.value ?? "";

    if (!current || !next || !confirm) {
      showMsg(msgEl, "Please fill in all password fields.", false);
      return;
    }
    if (next !== confirm) {
      showMsg(msgEl, "New passwords do not match.", false);
      return;
    }
    if (next.length < 8) {
      showMsg(msgEl, "New password must be at least 8 characters.", false);
      return;
    }

    btn.disabled = true;
    clearMsg(msgEl);
    try {
      await apiRequest("/auth/users/me/password", {
        method: "PATCH",
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      showMsg(msgEl, "Password updated successfully.", true);
      clone.reset();
    } catch (err) {
      showMsg(msgEl, err.message || "Failed to update password.", false);
    } finally {
      btn.disabled = false;
    }
  });
}

// ── Delete account ────────────────────────────────────────────────────────

function wireDeleteAccount() {
  const input = document.getElementById("settings-delete-confirm");
  const btn = document.getElementById("settings-delete-btn");
  const msg = document.getElementById("settings-delete-msg");
  if (!input || !btn) return;

  input.addEventListener("input", () => {
    btn.disabled = input.value.trim() !== "DELETE";
  });

  btn.addEventListener("click", async () => {
    if (input.value.trim() !== "DELETE") return;
    btn.disabled = true;
    try {
      await apiRequest("/auth/users/me", { method: "DELETE" });
      clearToken();
      window.location.reload();
    } catch (err) {
      if (msg) {
        msg.textContent = err.message || "Failed to delete account.";
        msg.className = "st-msg error";
        msg.classList.remove("hidden");
      }
      btn.disabled = false;
    }
  });
}

// ── Helpers ───────────────────────────────────────────────────────────────

function showMsg(el, text, isSuccess) {
  if (!el) return;
  el.textContent = text;
  el.className = isSuccess
    ? "settings-msg settings-msg-success"
    : "settings-msg settings-msg-error";
}

function clearMsg(el) {
  if (!el) return;
  el.textContent = "";
  el.className = "";
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function initials(name) {
  return (name || "?")
    .split(" ")
    .map((w) => w[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str || "";
  return div.innerHTML;
}
