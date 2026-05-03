import { getCurrentUser, joinLabByCode, joinLabByToken } from "../services/lab-api.js";

/**
 * AbortController used to cancel the document-level outside-click listener
 * from a previous mountLabSwitcher call, preventing stale handler accumulation.
 *
 * @type {AbortController|null}
 */
let _docClickController = null;

/**
 * Mounts a lab-switcher dropdown widget onto a trigger button.
 *
 * Creates (or reuses) a dropdown panel adjacent to the button that lists the
 * current user's labs and optionally includes a "Join a Lab" form. Selecting a
 * lab stores it in localStorage and invokes the onLabSelected callback. Any
 * previously registered outside-click listener is cancelled before the new one
 * is attached to prevent duplicate handlers across re-mounts.
 *
 * @param {string} btnId - The id of the button element that toggles the dropdown.
 * @param {object} options - Configuration options.
 * @param {Function} options.onLabSelected - Callback invoked after the active lab changes (either by selection or join).
 * @param {Function} [options.onLogout] - Reserved callback for logout action (currently unused).
 * @param {boolean} [options.showJoin=true] - Whether to render the "Join a Lab" section in the dropdown.
 * @returns {void}
 */
export function mountLabSwitcher(btnId, { onLabSelected, onLogout, showJoin = true }) {
  const btn = document.getElementById(btnId);
  if (!btn) return;

  // Cancel any previous outside-click listener to prevent stale handlers
  if (_docClickController) {
    _docClickController.abort();
  }
  _docClickController = new AbortController();

  let dropdown = btn.parentElement.querySelector(".lab-switcher-dropdown");
  if (!dropdown) {
    dropdown = document.createElement("div");
    dropdown.className = "lab-switcher-dropdown hidden";
    dropdown.innerHTML = `
      <div class="lsd-labs"></div>
      ${
        showJoin
          ? `
      <div class="lsd-divider"></div>
      <div class="lsd-join">
        <span class="lsd-heading">Join a Lab</span>
        <input type="text" class="lsd-input" placeholder="Enter code or paste invite link" />
        <button type="button" class="btn btn-primary btn-sm lsd-join-btn">Join</button>
        <div class="lsd-error hidden"></div>
      </div>`
          : ""
      }
    `;
    btn.parentElement.style.position = "relative";
    btn.parentElement.appendChild(dropdown);
  }

  const freshBtn = btn.cloneNode(true);
  btn.parentNode.replaceChild(freshBtn, btn);

  freshBtn.addEventListener("click", async (e) => {
    e.stopPropagation();
    const isOpen = !dropdown.classList.contains("hidden");
    if (isOpen) {
      dropdown.classList.add("hidden");
      return;
    }
    dropdown.classList.remove("hidden");
    await populateLabs(dropdown, onLabSelected);
  });

  document.addEventListener(
    "click",
    (e) => {
      if (!dropdown.contains(e.target) && e.target !== freshBtn) {
        dropdown.classList.add("hidden");
      }
    },
    { signal: _docClickController.signal }
  );

  const joinBtn = dropdown.querySelector(".lsd-join-btn");
  const input = dropdown.querySelector(".lsd-input");
  const errorEl = dropdown.querySelector(".lsd-error");

  if (!joinBtn) return;

  joinBtn.addEventListener("click", async () => {
    errorEl.classList.add("hidden");
    const raw = input.value.trim();
    if (!raw) return;

    joinBtn.disabled = true;
    try {
      let result;
      if (raw.includes("join=") || raw.includes("token=")) {
        const url = new URL(raw, window.location.origin);
        const token = url.searchParams.get("join") || url.searchParams.get("token");
        if (!token) throw new Error("Could not find token in link");
        result = await joinLabByToken(token);
      } else {
        result = await joinLabByCode(raw);
      }
      input.value = "";
      localStorage.setItem("active_lab_id", result.lab_id);
      localStorage.setItem("active_lab_name", result.lab_name);
      localStorage.setItem("active_lab_is_director", "0");
      dropdown.classList.add("hidden");
      if (onLabSelected) onLabSelected();
    } catch (err) {
      errorEl.textContent = err.message || "Could not join lab";
      errorEl.classList.remove("hidden");
    } finally {
      joinBtn.disabled = false;
    }
  });
}

/**
 * Fetches the current user's labs from the API and renders them as selectable
 * buttons inside the dropdown's lab list container. Marks the currently active
 * lab (read from localStorage) and attaches click handlers that persist the
 * selection to localStorage and invoke the onLabSelected callback.
 *
 * @param {HTMLElement} dropdown - The dropdown container element.
 * @param {Function} onLabSelected - Callback invoked after a lab is selected.
 * @returns {Promise<void>}
 */
async function populateLabs(dropdown, onLabSelected) {
  const container = dropdown.querySelector(".lsd-labs");
  container.innerHTML = '<div class="lsd-loading">Loading...</div>';
  try {
    const user = await getCurrentUser();
    const labs = user.labs || [];
    const activeId = localStorage.getItem("active_lab_id");
    if (!labs.length) {
      container.innerHTML = '<div class="lsd-empty">No labs yet</div>';
      return;
    }
    container.innerHTML = labs
      .map((lab) => {
        const active = lab.lab_id === activeId;
        const role = lab.is_director ? "Coordinator" : "Member";
        return `
          <button class="lsd-lab ${active ? "active" : ""}" data-lab-id="${lab.lab_id}" data-lab-name="${escapeAttr(lab.name)}" data-is-dir="${lab.is_director ? "1" : "0"}">
            <span class="lsd-lab-name">${escapeHtml(lab.name)}</span>
            <span class="lsd-lab-role">${role}${active ? " (current)" : ""}</span>
          </button>`;
      })
      .join("");

    container.querySelectorAll(".lsd-lab").forEach((el) => {
      el.addEventListener("click", () => {
        localStorage.setItem("active_lab_id", el.dataset.labId);
        localStorage.setItem("active_lab_name", el.dataset.labName);
        localStorage.setItem("active_lab_is_director", el.dataset.isDir);
        dropdown.classList.add("hidden");
        if (onLabSelected) onLabSelected();
      });
    });
  } catch {
    container.innerHTML = '<div class="lsd-empty">Could not load labs</div>';
  }
}

/**
 * Escapes a string for safe insertion as HTML text content, preventing XSS
 * when injecting arbitrary values into innerHTML.
 *
 * @param {string|null|undefined} s - The raw string to escape.
 * @returns {string} The HTML-escaped string.
 */
function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

/**
 * Escapes a string for safe use inside an HTML attribute value enclosed in
 * double quotes, preventing attribute injection attacks.
 *
 * @param {string|null|undefined} s - The raw string to escape.
 * @returns {string} The attribute-safe escaped string.
 */
function escapeAttr(s) {
  return String(s ?? "")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}
