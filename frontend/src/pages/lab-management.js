// ---------------------------------------------------------------------------
// lab-management.js — Lab Management section controller (coordinator only)
//
// Rendered inside the Lab Director dashboard as one of its sections. Owns
// the stats grid, members table (with remove), and invitations list (with
// create / copy / revoke). Backed by the lab-api mock layer for now.
// ---------------------------------------------------------------------------
import Chart from "chart.js/auto";
import { initUniCombo, initDeptCombo } from "../components/uni-combo.js";
import {
  getCurrentLab,
  getLabMembers,
  removeLabMember,
  updateMemberType,
  getLabStats,
  getLabSettings,
  updateLabSettings,
  getLabAISettings,
  updateLabAISettings,
  testLabAISettings,
  updateLabInfo,
  getInvitations,
  createInvitation,
  revokeInvitation,
  getMemberCharts,
  getLabEvaluationQuestions,
  addLabEvaluationQuestion,
  deleteLabEvaluationQuestion,
  resetLabEvaluationQuestions,
} from "../services/lab-api.js";

// Chart instances keyed by user_id so we can destroy before re-render
const _memberCharts = new Map();

let inited = false;
let maxReviewCount = 7;
let _aiSettings = null;
let _membersSort = "name_asc";
let _cachedMembers = [];

function _sortMembers(members, mode) {
  const arr = members.slice();
  const cmpStr = (a, b) =>
    String(a || "").localeCompare(String(b || ""), undefined, { sensitivity: "base" });
  const joinedTs = (m) => (m.joined_at ? new Date(m.joined_at).getTime() || 0 : 0);
  const roleRank = (m) =>
    m.is_director ? 0 : m.member_type === "member" ? 1 : m.member_type === "guest" ? 2 : 3;
  switch (mode) {
    case "name_desc":
      arr.sort((a, b) => cmpStr(b.full_name, a.full_name));
      break;
    case "joined_desc":
      arr.sort((a, b) => joinedTs(b) - joinedTs(a));
      break;
    case "joined_asc":
      arr.sort((a, b) => joinedTs(a) - joinedTs(b));
      break;
    case "published_desc":
      arr.sort((a, b) => (b.published_papers_count ?? 0) - (a.published_papers_count ?? 0));
      break;
    case "published_asc":
      arr.sort((a, b) => (a.published_papers_count ?? 0) - (b.published_papers_count ?? 0));
      break;
    case "workload_desc":
      arr.sort((a, b) => (b.current_workload ?? 0) - (a.current_workload ?? 0));
      break;
    case "workload_asc":
      arr.sort((a, b) => (a.current_workload ?? 0) - (b.current_workload ?? 0));
      break;
    case "role":
      arr.sort((a, b) => roleRank(a) - roleRank(b) || cmpStr(a.full_name, b.full_name));
      break;
    case "name_asc":
    default:
      arr.sort((a, b) => cmpStr(a.full_name, b.full_name));
      break;
  }
  return arr;
}

function _wireMembersSort() {
  const sel = document.getElementById("lm-sort-select");
  if (!sel || sel.dataset.wired === "1") return;
  sel.dataset.wired = "1";
  sel.value = _membersSort;
  sel.addEventListener("change", () => {
    _membersSort = sel.value;
    renderMembers(_cachedMembers);
  });
}

/**
 * Called by lab-director-dashboard.js every time the Lab Management section
 * becomes visible. First call wires event listeners; subsequent calls just
 * refresh data.
 */
/**
 * Entry point called by lab-director-dashboard.js each time the Lab
 * Management section becomes visible. Wires static event handlers on the
 * first call, then delegates to the appropriate refresh function based on
 * which sub-section is being shown.
 *
 * @async
 * @param {string} [subSection] - Optional sub-section identifier. Accepted
 *   values are `"lab-members"` and `"lab-settings"`. Any other value (or
 *   omitting the argument) triggers a full refresh of all panels.
 * @returns {Promise<void>}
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

/**
 * Performs a full reload of all Lab Management panels: stats, members table,
 * invitations list, settings form, lab-info form, and AI settings form.
 * All API calls are made in parallel; a console error is logged if any fail.
 *
 * @async
 * @returns {Promise<void>}
 */
async function refresh() {
  try {
    const [stats, membersRes, invitesRes, settingsRes, labInfo, aiSettingsRes] = await Promise.all([
      getLabStats(),
      getLabMembers(),
      getInvitations(),
      getLabSettings().catch(() => ({ max_review_count: 7 })),
      getCurrentLab().catch(() => null),
      getLabAISettings().catch(() => null),
    ]);
    maxReviewCount = settingsRes.max_review_count ?? 7;
    renderStats(stats);
    renderMembers(membersRes.members);
    renderInvites(invitesRes.invitations);
    syncSettingsInput();
    if (labInfo) syncLabInfoForm(labInfo);
    if (aiSettingsRes) {
      _aiSettings = aiSettingsRes;
      syncAISettingsForm(aiSettingsRes);
    }
  } catch (err) {
    console.error("[lab-management] refresh failed:", err);
  }
}

/**
 * Reloads only the members table and the current max-review-count setting.
 * Used when navigating directly to the "lab-members" sub-section so that the
 * heavier settings/stats panels are not fetched unnecessarily.
 *
 * @async
 * @returns {Promise<void>}
 */
async function refreshMembers() {
  try {
    const [membersRes, settingsRes] = await Promise.all([
      getLabMembers(),
      getLabSettings().catch(() => ({ max_review_count: 7 })),
    ]);
    maxReviewCount = settingsRes.max_review_count ?? 7;
    renderMembers(membersRes.members);
  } catch (err) {
    console.error("[lab-management] refreshMembers failed:", err);
  }
}

/**
 * Reloads all panels shown on the "lab-settings" sub-section: stats, invites,
 * settings form, lab-info form, AI settings form, and evaluation questions.
 * Member rows are intentionally skipped because the members table is not
 * visible on this sub-section.
 *
 * @async
 * @returns {Promise<void>}
 */
async function refreshSettings() {
  try {
    const [stats, invitesRes, settingsRes, labInfo, aiSettingsRes] = await Promise.all([
      getLabStats(),
      getInvitations(),
      getLabSettings().catch(() => ({ max_review_count: 7 })),
      getCurrentLab().catch(() => null),
      getLabAISettings().catch(() => null),
    ]);
    maxReviewCount = settingsRes.max_review_count ?? 7;
    renderStats(stats);
    renderInvites(invitesRes.invitations);
    syncSettingsInput();
    if (labInfo) syncLabInfoForm(labInfo);
    if (aiSettingsRes) {
      _aiSettings = aiSettingsRes;
      syncAISettingsForm(aiSettingsRes);
    }
    await refreshEvalQuestions();
  } catch (err) {
    console.error("[lab-management] refreshSettings failed:", err);
  }
}

/**
 * Fetches the lab's evaluation questions from the API and re-renders the
 * evaluation question list. Called after every add/delete/reset action so the
 * UI always reflects the current server state.
 *
 * @async
 * @returns {Promise<void>}
 */
async function refreshEvalQuestions() {
  try {
    const questions = await getLabEvaluationQuestions();
    renderEvalQuestions(questions);
  } catch (err) {
    console.error("[lab-management] refreshEvalQuestions failed:", err);
  }
}

/**
 * Renders the evaluation question cards into `#lm-eval-questions-list`.
 * Shows the empty-state placeholder when the array is empty. Each card
 * receives a remove button that calls the delete API and refreshes the list.
 *
 * @param {Array<{question_id: string, question_text: string, max_score: number}>} questions
 *   The evaluation questions returned by the API.
 * @returns {void}
 */
function renderEvalQuestions(questions) {
  const list = document.getElementById("lm-eval-questions-list");
  const empty = document.getElementById("lm-eval-questions-empty");
  if (!list) return;
  list.innerHTML = "";
  if (!questions || questions.length === 0) {
    empty?.classList.remove("hidden");
    return;
  }
  empty?.classList.add("hidden");
  questions.forEach((q) => {
    const li = document.createElement("li");
    li.className = "lm-eval-question-item";
    li.innerHTML = `
      <span class="lm-eval-question-text">${q.question_text}</span>
      <span class="lm-eval-question-score">(max ${q.max_score} ★)</span>
      <button class="lm-eval-remove-btn" data-id="${q.question_id}" title="Remove">✕</button>
    `;
    li.querySelector(".lm-eval-remove-btn").addEventListener("click", async () => {
      if (!confirm("Remove this question?")) return;
      const msg = document.getElementById("lm-eval-msg");
      try {
        await deleteLabEvaluationQuestion(q.question_id);
        await refreshEvalQuestions();
      } catch (err) {
        if (msg) {
          msg.textContent = err.message || "Failed to remove.";
          msg.className = "lm-settings-msg error";
          msg.classList.remove("hidden");
        }
      }
    });
    list.appendChild(li);
  });
}

/**
 * Populates the Lab Information form inputs (`#lm-info-*`) with the values
 * from the provided lab object. Missing or null values are rendered as an
 * empty string so no stale placeholder is left behind.
 *
 * @param {{ name?: string, university?: string, department?: string, research_area?: string, website?: string }} lab
 *   The lab data object returned by {@link getCurrentLab}.
 * @returns {void}
 */
function syncLabInfoForm(lab) {
  const set = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.value = val ?? "";
  };
  set("lm-info-name", lab.name);
  set("lm-info-university", lab.university);
  set("lm-info-department", lab.department);
  set("lm-info-area", lab.research_area);
  set("lm-info-website", lab.website);
}

/**
 * Writes the current value of the module-level `maxReviewCount` variable into
 * the `#lm-max-review-count` input so the form always reflects the last-loaded
 * server value. Should be called after any fetch that updates `maxReviewCount`.
 *
 * @returns {void}
 */
function syncSettingsInput() {
  const input = document.getElementById("lm-max-review-count");
  if (input) input.value = maxReviewCount;
}

/**
 * Shows or hides the API-key and Ollama-endpoint rows in the AI settings form
 * based on the selected provider. Also resets the model-name field to the
 * appropriate default when the user switches between providers.
 *
 * @param {string} provider - The provider value from the select element
 *   (e.g. `"gemini"` or `"ollama"`).
 * @returns {void}
 */
function _toggleAIProviderUI(provider) {
  const apiKeyRow = document.getElementById("lm-ai-api-key-row");
  const endpointRow = document.getElementById("lm-ai-endpoint-row");
  const helpRow = document.getElementById("lm-ai-ollama-help-row");

  const isGemini = (provider || "gemini").toLowerCase() === "gemini";
  apiKeyRow?.classList.toggle("hidden", !isGemini);
  endpointRow?.classList.toggle("hidden", isGemini);
  helpRow?.classList.toggle("hidden", isGemini);

  const modelEl = document.getElementById("lm-ai-model-name");
  if (modelEl && (!modelEl.value || ["gemini-2.5-pro", "mistral:latest"].includes(modelEl.value))) {
    modelEl.value = isGemini ? "gemini-2.5-pro" : "mistral:latest";
  }
}

/**
 * Populates the AI settings form with values from the given AI settings
 * object. Adjusts visible rows for the selected provider via
 * {@link _toggleAIProviderUI} and shows the "key saved" indicator when a key
 * is already stored. The API key input is intentionally left blank to avoid
 * displaying a saved secret.
 *
 * @param {{ provider?: string, model_name?: string, endpoint_url?: string, effort?: string, additional_system_instructions?: string, has_api_key?: boolean }} ai
 *   The AI settings object returned by {@link getLabAISettings}.
 * @returns {void}
 */
function syncAISettingsForm(ai) {
  const providerEl = document.getElementById("lm-ai-provider");
  const modelEl = document.getElementById("lm-ai-model-name");
  const endpointEl = document.getElementById("lm-ai-endpoint-url");
  const effortEl = document.getElementById("lm-ai-effort");
  const instrEl = document.getElementById("lm-ai-system-instructions");
  const apiKeySaved = document.getElementById("lm-ai-api-key-saved");

  if (providerEl) providerEl.value = (ai.provider || "gemini").toLowerCase();
  if (modelEl) modelEl.value = ai.model_name || "";
  if (endpointEl) endpointEl.value = ai.endpoint_url || "";
  if (effortEl) effortEl.value = (ai.effort || "medium").toLowerCase();
  if (instrEl) instrEl.value = ai.additional_system_instructions || "";

  _toggleAIProviderUI((ai.provider || "gemini").toLowerCase());
  if (apiKeySaved) apiKeySaved.style.display = ai.has_api_key ? "inline" : "none";

  // Never pre-fill API key
  const apiKeyInput = document.getElementById("lm-ai-api-key");
  if (apiKeyInput) apiKeyInput.value = "";
}

/**
 * Reads all AI settings fields from the DOM and returns a sanitised payload
 * ready for the API. The `endpoint_url` is only included when the provider is
 * `"ollama"`; the `api_key` field is omitted (set to `null`) when the input is
 * left blank so an existing saved key is not inadvertently cleared.
 *
 * @returns {{ provider: string, model_name: string, endpoint_url: string|null, effort: string, api_key: string|null, additional_system_instructions: string|null }}
 */
function _readAISettingsFromForm() {
  const provider = (document.getElementById("lm-ai-provider")?.value || "gemini").toLowerCase();
  const model_name = (document.getElementById("lm-ai-model-name")?.value || "").trim();
  const endpoint_url = (document.getElementById("lm-ai-endpoint-url")?.value || "").trim() || null;
  const effort = (document.getElementById("lm-ai-effort")?.value || "medium").toLowerCase();
  const additional_system_instructions =
    (document.getElementById("lm-ai-system-instructions")?.value || "").trim() || null;
  const apiKeyRaw = (document.getElementById("lm-ai-api-key")?.value || "").trim();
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

/**
 * Displays a transient status message in the AI settings message element
 * (`#lm-ai-settings-msg`). The message auto-hides after a delay that is
 * shorter for success (2.2 s) than for errors (4.5 s).
 *
 * @param {string} text - The message text to display.
 * @param {boolean} ok - `true` for a success style, `false` for an error style.
 * @returns {void}
 */
function _showAISettingsMsg(text, ok) {
  const msg = document.getElementById("lm-ai-settings-msg");
  if (!msg) return;
  msg.textContent = text;
  msg.className = `lm-settings-msg ${ok ? "success" : "error"}`;
  msg.classList.remove("hidden");
  setTimeout(() => msg.classList.add("hidden"), ok ? 2200 : 4500);
}

// ── Stats ─────────────────────────────────────────────────────────────────

/**
 * Updates the four stats counters in the Lab Management header strip with the
 * values returned by the API. Defaults to `0` when a field is absent.
 *
 * @param {{ member_count?: number, active_invitations?: number, total_papers?: number, pending_reviews?: number }} stats
 *   The statistics object returned by {@link getLabStats}.
 * @returns {void}
 */
function renderStats(stats) {
  setText("lm-stat-members", stats.member_count ?? 0);
  setText("lm-stat-invites", stats.active_invitations ?? 0);
  setText("lm-stat-papers", stats.total_papers ?? 0);
  setText("lm-stat-reviews", stats.pending_reviews ?? 0);
}

// ── Members table ─────────────────────────────────────────────────────────

/**
 * Generates the HTML string for a colour-coded workload progress bar.
 * The bar turns green at ≤ 50 %, amber at ≤ 80 %, and red above 80 % of the
 * configured `maxReviewCount`.
 *
 * @param {number} workload - The number of active review assignments for the member.
 * @returns {string} An HTML string containing the workload bar markup.
 */
function _workloadBar(workload) {
  const max = maxReviewCount || 7;
  const pct = Math.min(100, Math.round((workload / max) * 100));
  const color = pct <= 50 ? "#10b981" : pct <= 80 ? "#f59e0b" : "#ef4444";
  return `
    <div class="lm-workload-wrap">
      <div class="lm-workload-bar">
        <div class="lm-workload-fill" style="width:${pct}%;background:${color};"></div>
      </div>
      <span class="lm-workload-label" style="color:${color};">${workload}/${max}</span>
    </div>`;
}

function _destroyMemberCharts() {
  _memberCharts.forEach(({ evalChart, activityChart }) => {
    evalChart?.destroy();
    activityChart?.destroy();
  });
  _memberCharts.clear();
}

function renderMembers(members) {
  _cachedMembers = members || [];
  _wireMembersSort();

  const tbody = document.getElementById("lm-members-tbody");
  const empty = document.getElementById("lm-members-empty");
  if (!tbody) return;

  _destroyMemberCharts();

  if (!members?.length) {
    tbody.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }
  empty?.classList.add("hidden");

  members = _sortMembers(members, _membersSort);

  tbody.innerHTML = members
    .map((m) => {
      const uid = escapeHtml(m.user_id);
      const roleCell = m.is_director
        ? `<span class="lm-badge">Director</span>`
        : `<select class="lm-role-select" data-member-id="${uid}" data-member-name="${escapeHtml(m.full_name ?? "")}">
             <option value="member"${m.member_type === "member" ? " selected" : ""}>Member</option>
             <option value="guest"${m.member_type === "guest" ? " selected" : ""}>Guest</option>
           </select>`;
      return `
      <tr data-member-id="${uid}">
        <td class="lm-name-cell">${escapeHtml(m.full_name ?? "—")}</td>
        <td>${roleCell}</td>
        <td class="lm-date-cell">${formatDate(m.joined_at)}</td>
        <td class="lm-num-cell">${m.published_papers_count ?? 0}</td>
        <td class="lm-workload-cell">${_workloadBar(m.current_workload ?? 0)}</td>
        <td style="text-align:right;">
          <div style="display:flex;align-items:center;justify-content:flex-end;gap:8px;">
            <button class="lm-chart-toggle-btn" type="button" data-chart-uid="${uid}" title="View statistics">Stats ▾</button>
            ${
              m.is_director
                ? '<span class="lm-muted">—</span>'
                : `<button class="ld-btn danger lm-remove-btn" type="button" data-remove-id="${uid}" data-remove-name="${escapeHtml(m.full_name ?? "")}">Remove</button>`
            }
          </div>
        </td>
      </tr>
      <tr class="lm-charts-tr hidden" id="lm-charts-tr-${uid}">
        <td colspan="6">
          <div class="lm-charts-dropdown">
            <div class="lm-charts-grid">
              <div class="lm-chart-item">
                <p class="lm-chart-item-title">Evaluation Score Trend</p>
                <div class="lm-chart-item-wrap"><canvas id="lm-eval-${uid}"></canvas></div>
              </div>
              <div class="lm-chart-item">
                <p class="lm-chart-item-title">Review Activity</p>
                <div class="lm-chart-item-wrap"><canvas id="lm-activity-${uid}"></canvas></div>
              </div>
            </div>
          </div>
        </td>
      </tr>`;
    })
    .join("");

  tbody.querySelectorAll(".lm-chart-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", () => _toggleMemberCharts(btn));
  });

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

  tbody.querySelectorAll(".lm-role-select").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const id = sel.dataset.memberId;
      const name = sel.dataset.memberName;
      const newType = sel.value;
      const prev =
        sel.querySelector("[selected]")?.value ?? (newType === "member" ? "guest" : "member");
      sel.disabled = true;
      try {
        await updateMemberType(id, newType);
        sel.querySelectorAll("option").forEach((o) => {
          o.selected = o.value === newType;
          if (o.value === newType) o.setAttribute("selected", "");
          else o.removeAttribute("selected");
        });
      } catch (err) {
        alert(err.message || "Failed to update role.");
        sel.value = prev;
      } finally {
        sel.disabled = false;
      }
    });
  });
}

async function _toggleMemberCharts(btn) {
  const uid = btn.dataset.chartUid;
  const row = document.getElementById(`lm-charts-tr-${uid}`);
  if (!row) return;

  const isOpen = !row.classList.contains("hidden");
  if (isOpen) {
    row.classList.add("hidden");
    btn.textContent = "Stats ▾";
    btn.classList.remove("active");
    return;
  }

  row.classList.remove("hidden");
  btn.textContent = "Stats ▴";
  btn.classList.add("active");

  if (_memberCharts.has(uid)) return;

  const evalCanvas = document.getElementById(`lm-eval-${uid}`);
  const actCanvas = document.getElementById(`lm-activity-${uid}`);

  try {
    const data = await getMemberCharts(uid);
    _memberCharts.set(uid, {
      evalChart: _renderEvalTrendChart(evalCanvas, data.evaluation_trend || []),
      activityChart: _renderActivityChart(actCanvas, data.review_activity || []),
    });
  } catch (err) {
    console.error("[member-charts] failed for", uid, err);
    const msg = err?.message || "Could not load data.";
    if (evalCanvas) _renderChartError(evalCanvas, msg);
    if (actCanvas) _renderChartError(actCanvas, msg);
    _memberCharts.set(uid, { evalChart: null, activityChart: null });
  }
}

function _chartTextColor() {
  return (
    getComputedStyle(document.documentElement).getPropertyValue("--text-secondary").trim() ||
    "#64748b"
  );
}

function _chartGridColor() {
  return (
    getComputedStyle(document.documentElement).getPropertyValue("--border-card").trim() || "#e2e8f0"
  );
}

function _renderChartError(canvas, msg) {
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = _chartTextColor();
  ctx.font = "12px Inter, sans-serif";
  ctx.textAlign = "center";
  ctx.fillText(msg, canvas.width / 2, canvas.height / 2);
}

function _renderEvalTrendChart(canvas, data) {
  if (!canvas) return null;
  if (!data.length) {
    _renderChartError(canvas, "No evaluations yet.");
    return null;
  }

  return new Chart(canvas, {
    type: "line",
    data: {
      labels: data.map((d) => d.month),
      datasets: [
        {
          label: "Avg Score",
          data: data.map((d) => d.avg_score),
          borderColor: "#6366f1",
          backgroundColor: "rgba(99,102,241,0.12)",
          borderWidth: 2,
          pointRadius: 4,
          pointBackgroundColor: "#6366f1",
          fill: true,
          tension: 0.35,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: {
          min: 0,
          max: 5,
          grid: { color: _chartGridColor() },
          ticks: {
            color: _chartTextColor(),
            font: { size: 11, family: "Inter, sans-serif" },
            stepSize: 1,
          },
        },
        x: {
          grid: { display: false },
          ticks: { color: _chartTextColor(), font: { size: 11, family: "Inter, sans-serif" } },
        },
      },
    },
  });
}

function _renderActivityChart(canvas, data) {
  if (!canvas) return null;
  if (!data.length) {
    _renderChartError(canvas, "No reviews submitted yet.");
    return null;
  }

  return new Chart(canvas, {
    type: "bar",
    data: {
      labels: data.map((d) => d.month),
      datasets: [
        {
          label: "Reviews",
          data: data.map((d) => d.count),
          backgroundColor: "rgba(34,197,94,0.7)",
          borderColor: "rgba(34,197,94,1)",
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: {
          beginAtZero: true,
          grid: { color: _chartGridColor() },
          ticks: {
            color: _chartTextColor(),
            font: { size: 11, family: "Inter, sans-serif" },
            stepSize: 1,
            precision: 0,
          },
        },
        x: {
          grid: { display: false },
          ticks: { color: _chartTextColor(), font: { size: 11, family: "Inter, sans-serif" } },
        },
      },
    },
  });
}

// ── Invitations list ──────────────────────────────────────────────────────

function renderInvites(invites) {
  const list = document.getElementById("lm-invites-list");
  const empty = document.getElementById("lm-invites-empty");
  if (!list) return;

  // Only show active (usable) invitations
  const active = (invites ?? []).filter((inv) => inv.is_usable);

  if (!active.length) {
    list.innerHTML = "";
    empty?.classList.remove("hidden");
    return;
  }
  empty?.classList.add("hidden");

  list.innerHTML = active
    .map((inv) => {
      const state = "Active";
      const stateClass = "active";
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
          </div>
          <div class="lm-invite-actions">
            <button class="ld-btn secondary" type="button" data-copy-text="${escapeHtml(inv.code)}">Copy code</button>
            <button class="ld-btn danger lm-revoke-btn" type="button" data-revoke-id="${escapeHtml(inv.id)}">Delete</button>
          </div>
        </div>`;
    })
    .join("");

  list.querySelectorAll("[data-copy-text]").forEach((btn) => {
    btn.addEventListener("click", () => copyToClipboard(btn.dataset.copyText, btn));
  });
  list.querySelectorAll(".lm-revoke-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (
        !confirm(
          "Revoke this invitation? Anyone still holding the code or link won't be able to use it."
        )
      )
        return;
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
    document
      .querySelectorAll("#lm-member-type-toggle .lm-type-opt")
      .forEach((b) => b.classList.remove("active"));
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

  // ── AI settings wiring ────────────────────────────────────────────────
  document.getElementById("lm-ai-provider")?.addEventListener("change", (e) => {
    _toggleAIProviderUI(e.target.value);
  });

  document.getElementById("lm-ai-test-btn")?.addEventListener("click", async () => {
    const btn = document.getElementById("lm-ai-test-btn");
    const saveBtn = document.getElementById("lm-ai-save-btn");
    if (btn) btn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    try {
      const payload = _readAISettingsFromForm();
      await testLabAISettings(payload);
      _showAISettingsMsg("Connection successful.", true);
    } catch (err) {
      _showAISettingsMsg(err?.message || "Connection failed.", false);
    } finally {
      if (btn) btn.disabled = false;
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  document.getElementById("lm-ai-settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("lm-ai-save-btn");
    const testBtn = document.getElementById("lm-ai-test-btn");
    if (btn) btn.disabled = true;
    if (testBtn) testBtn.disabled = true;
    try {
      const payload = _readAISettingsFromForm();
      if (!payload.model_name) {
        _showAISettingsMsg("Model name is required.", false);
        return;
      }
      const res = await updateLabAISettings(payload);
      _aiSettings = res;
      syncAISettingsForm(res);
      _showAISettingsMsg("AI settings saved.", true);
    } catch (err) {
      _showAISettingsMsg(err?.message || "Failed to save AI settings.", false);
    } finally {
      if (btn) btn.disabled = false;
      if (testBtn) testBtn.disabled = false;
    }
  });

  const labInfoForm = document.getElementById("lm-lab-info-form");

  initUniCombo("lm-info-university", "lm-uni-dropdown", "lm-uni-combo-wrap");
  initDeptCombo("lm-info-department", "lm-dept-dropdown", "lm-dept-combo-wrap");

  // snapshot values so Cancel can restore them
  let _labInfoSnapshot = {};
  const _snapLabInfo = () => {
    _labInfoSnapshot = {
      name: document.getElementById("lm-info-name")?.value ?? "",
      university: document.getElementById("lm-info-university")?.value ?? "",
      department: document.getElementById("lm-info-department")?.value ?? "",
      area: document.getElementById("lm-info-area")?.value ?? "",
      website: document.getElementById("lm-info-website")?.value ?? "",
    };
  };
  const _restoreLabInfo = () => {
    const set = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.value = v;
    };
    set("lm-info-name", _labInfoSnapshot.name);
    set("lm-info-university", _labInfoSnapshot.university);
    set("lm-info-department", _labInfoSnapshot.department);
    set("lm-info-area", _labInfoSnapshot.area);
    set("lm-info-website", _labInfoSnapshot.website);
  };

  document.getElementById("lm-info-edit-btn")?.addEventListener("click", () => {
    _snapLabInfo();
    if (labInfoForm) labInfoForm.dataset.editing = "true";
    document.getElementById("lm-info-name")?.focus();
  });

  document.getElementById("lm-info-cancel-btn")?.addEventListener("click", () => {
    _restoreLabInfo();
    if (labInfoForm) labInfoForm.dataset.editing = "false";
    const msg = document.getElementById("lm-info-msg");
    msg?.classList.add("hidden");
  });

  labInfoForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById("lm-info-save-btn");
    const msg = document.getElementById("lm-info-msg");
    if (saveBtn) saveBtn.disabled = true;
    try {
      const updated = await updateLabInfo({
        name: document.getElementById("lm-info-name")?.value.trim() || null,
        university: document.getElementById("lm-info-university")?.value.trim() || null,
        department: document.getElementById("lm-info-department")?.value.trim() || null,
        research_area: document.getElementById("lm-info-area")?.value.trim() || null,
        website: document.getElementById("lm-info-website")?.value.trim() || null,
      });
      syncLabInfoForm(updated);
      if (labInfoForm) labInfoForm.dataset.editing = "false";
      if (msg) {
        msg.textContent = "Lab information updated.";
        msg.className = "lm-settings-msg success";
        msg.classList.remove("hidden");
      }
      setTimeout(() => msg?.classList.add("hidden"), 2500);
    } catch (err) {
      if (msg) {
        msg.textContent = err.message || "Failed to save.";
        msg.className = "lm-settings-msg error";
        msg.classList.remove("hidden");
      }
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  const settingsForm = document.getElementById("lm-settings-form");
  settingsForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const val = parseInt(document.getElementById("lm-max-review-count")?.value, 10);
    if (!val || val < 1) return;
    const saveBtn = document.getElementById("lm-settings-save-btn");
    const msg = document.getElementById("lm-settings-msg");
    if (saveBtn) saveBtn.disabled = true;
    try {
      const res = await updateLabSettings({ max_review_count: val });
      maxReviewCount = res.max_review_count ?? val;
      if (msg) {
        msg.textContent = "Saved.";
        msg.className = "lm-settings-msg success";
        msg.classList.remove("hidden");
      }
      setTimeout(() => msg?.classList.add("hidden"), 2000);
      await refreshMembers();
    } catch (err) {
      if (msg) {
        msg.textContent = err.message || "Failed to save.";
        msg.className = "lm-settings-msg error";
        msg.classList.remove("hidden");
      }
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  const evalAddForm = document.getElementById("lm-eval-add-form");
  evalAddForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const textInput = document.getElementById("lm-eval-new-question");
    const msg = document.getElementById("lm-eval-msg");
    const text = textInput?.value.trim();
    if (!text) return;
    const submitBtn = evalAddForm.querySelector("button[type=submit]");
    if (submitBtn) submitBtn.disabled = true;
    try {
      await addLabEvaluationQuestion(text, 5);
      if (textInput) textInput.value = "";
      await refreshEvalQuestions();
      if (msg) {
        msg.textContent = "Question added.";
        msg.className = "lm-settings-msg success";
        msg.classList.remove("hidden");
        setTimeout(() => msg.classList.add("hidden"), 2000);
      }
    } catch (err) {
      if (msg) {
        msg.textContent = err.message || "Failed to add.";
        msg.className = "lm-settings-msg error";
        msg.classList.remove("hidden");
      }
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  document.getElementById("lm-eval-reset-btn")?.addEventListener("click", async () => {
    if (
      !confirm(
        "Reset evaluation questions to global defaults? This will remove all custom questions."
      )
    )
      return;
    const msg = document.getElementById("lm-eval-msg");
    try {
      await resetLabEvaluationQuestions();
      await refreshEvalQuestions();
      if (msg) {
        msg.textContent = "Questions reset to defaults.";
        msg.className = "lm-settings-msg success";
        msg.classList.remove("hidden");
        setTimeout(() => msg.classList.add("hidden"), 2500);
      }
    } catch (err) {
      if (msg) {
        msg.textContent = err.message || "Failed to reset.";
        msg.className = "lm-settings-msg error";
        msg.classList.remove("hidden");
      }
    }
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
  if (codeEl) codeEl.textContent = inv.code;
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
    setTimeout(() => {
      btn.textContent = original;
    }, 1200);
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
