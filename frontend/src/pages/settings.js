import { apiRequest } from "../services/api.js";
import { clearToken } from "../services/auth.js";
import { leaveLab, getLabAISettings, updateLabAISettings, testLabAISettings } from "../services/lab-api.js";
import { currentTheme, toggleTheme, colorblindKey } from "../components/theme.js";

export async function initSettings() {
  let user;
  try {
    user = await apiRequest("/auth/me");
  } catch {
    return;
  }

  wireAppearance();
  // AI settings is lab-scoped; only visible if caller can access /labs/current/ai-settings
  // (typically lab coordinator).
  // eslint-disable-next-line no-void
  void wireAISettings();

  const nameInput = document.getElementById("settings-full-name");
  if (nameInput) nameInput.value = user.full_name || "";

  setText("settings-info-email", user.email || "—");
  setText(
    "settings-info-since",
    user.created_at ? new Date(user.created_at).toLocaleDateString() : "—"
  );

  renderLabs(user.labs || []);
  wireProfileForm(user);
  wirePasswordForm();
  wireDeleteAccount();
}

// ── AI Settings ───────────────────────────────────────────────────────────

function _toggleAIProviderUI(provider) {
  const apiKeyRow = document.getElementById("settings-ai-api-key-row");
  const endpointRow = document.getElementById("settings-ai-endpoint-row");
  const isGemini = (provider || "gemini").toLowerCase() === "gemini";
  apiKeyRow?.classList.toggle("hidden", !isGemini);
  endpointRow?.classList.toggle("hidden", isGemini);
}

function _showAIMsg(text, type) {
  const el = document.getElementById("settings-ai-msg");
  if (!el) return;
  el.textContent = text;
  el.className = `st-msg ${type}`;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), type === "success" ? 2200 : 4500);
}

function _readAISettingsForm() {
  const provider = (document.getElementById("settings-ai-provider")?.value || "gemini").toLowerCase();
  const model_name = (document.getElementById("settings-ai-model-name")?.value || "").trim();
  const endpoint_url = (document.getElementById("settings-ai-endpoint-url")?.value || "").trim() || null;
  const effort = (document.getElementById("settings-ai-effort")?.value || "medium").toLowerCase();
  const additional_system_instructions =
    (document.getElementById("settings-ai-system-instructions")?.value || "").trim() || null;
  const apiKeyRaw = (document.getElementById("settings-ai-api-key")?.value || "").trim();
  const api_key = apiKeyRaw ? apiKeyRaw : null;

  return {
    provider,
    model_name,
    endpoint_url: provider === "ollama" ? endpoint_url : null,
    effort,
    api_key,
    additional_system_instructions,
  };
}

async function wireAISettings() {
  const card = document.getElementById("settings-ai-card");
  const heading = document.getElementById("settings-ai-heading");
  if (!card || !heading) return;

  let current = null;
  try {
    current = await getLabAISettings();
  } catch {
    // Not available for this user/lab. Keep hidden.
    return;
  }

  heading.style.display = "";
  card.style.display = "";

  const providerEl = document.getElementById("settings-ai-provider");
  const modelEl = document.getElementById("settings-ai-model-name");
  const endpointEl = document.getElementById("settings-ai-endpoint-url");
  const effortEl = document.getElementById("settings-ai-effort");
  const instrEl = document.getElementById("settings-ai-system-instructions");
  const apiKeySaved = document.getElementById("settings-ai-api-key-saved");
  const apiKeyInput = document.getElementById("settings-ai-api-key");

  if (providerEl) providerEl.value = (current.provider || "gemini").toLowerCase();
  if (modelEl) modelEl.value = current.model_name || "";
  if (endpointEl) endpointEl.value = current.endpoint_url || "http://localhost:11434";
  if (effortEl) effortEl.value = (current.effort || "medium").toLowerCase();
  if (instrEl) instrEl.value = current.additional_system_instructions || "";
  if (apiKeySaved) apiKeySaved.style.display = current.has_api_key ? "block" : "none";
  if (apiKeyInput) apiKeyInput.value = "";

  _toggleAIProviderUI(providerEl?.value || "gemini");

  providerEl?.addEventListener("change", (e) => _toggleAIProviderUI(e.target.value));

  document.getElementById("settings-ai-test-btn")?.addEventListener("click", async () => {
    const btn = document.getElementById("settings-ai-test-btn");
    const saveBtn = document.getElementById("settings-ai-save-btn");
    if (btn) btn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    try {
      const payload = _readAISettingsForm();
      await testLabAISettings(payload);
      _showAIMsg("Connection successful.", "success");
    } catch (err) {
      _showAIMsg(err.message || "Connection failed.", "error");
    } finally {
      if (btn) btn.disabled = false;
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  const form = document.getElementById("settings-ai-form");
  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("settings-ai-save-btn");
    const testBtn = document.getElementById("settings-ai-test-btn");
    if (btn) btn.disabled = true;
    if (testBtn) testBtn.disabled = true;
    try {
      const payload = _readAISettingsForm();
      if (!payload.model_name) {
        _showAIMsg("Model name is required.", "error");
        return;
      }
      if (payload.provider === "gemini" && !payload.api_key && !current?.has_api_key) {
        _showAIMsg("Gemini API key is required.", "error");
        return;
      }
      if (payload.provider === "ollama" && !payload.endpoint_url) {
        _showAIMsg("Ollama endpoint URL is required.", "error");
        return;
      }
      const res = await updateLabAISettings(payload);
      current = res;
      if (apiKeySaved) apiKeySaved.style.display = res.has_api_key ? "block" : "none";
      if (providerEl) providerEl.value = (res.provider || "gemini").toLowerCase();
      if (modelEl) modelEl.value = res.model_name || "";
      if (endpointEl) endpointEl.value = res.endpoint_url || "http://localhost:11434";
      if (effortEl) effortEl.value = (res.effort || "medium").toLowerCase();
      if (instrEl) instrEl.value = res.additional_system_instructions || "";
      if (apiKeyInput) apiKeyInput.value = "";
      _toggleAIProviderUI(providerEl?.value || "gemini");
      _showAIMsg("AI settings saved.", "success");
    } catch (err) {
      _showAIMsg(err.message || "Failed to save AI settings.", "error");
    } finally {
      if (btn) btn.disabled = false;
      if (testBtn) testBtn.disabled = false;
    }
  });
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

    btn.disabled = true;
    clearMsg(msgEl);
    try {
      await apiRequest("/auth/users/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName }),
      });
      showMsg(msgEl, "Profile updated successfully.", true);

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
