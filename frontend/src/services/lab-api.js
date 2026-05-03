// ---------------------------------------------------------------------------
// lab-api.js — Lab system API (MOCK layer)
//
// This module is the single swap-point for the real backend. Every function
// here currently returns fake data from an in-memory store so the UI can be
// built without waiting for FastAPI endpoints. When the backend lands, each
// function body will be replaced by a real apiRequest() call. Signatures and
// return shapes mirror the endpoint contract in the backend brief, so call
// sites shouldn't need to change.
//
// All data is persisted to localStorage under LAB_MOCK_KEY so page reloads
// don't reset lab state during development.
// ---------------------------------------------------------------------------

import { apiRequest } from "./api.js";
import { hasRealToken } from "./auth.js";

const LAB_MOCK_KEY = "lab_mock_store_v1";
const FRONTEND_BASE = window.location.origin;

// ─── Store ────────────────────────────────────────────────────────────────

/**
 * Loads the mock data store from localStorage. If no stored data exists or
 * parsing fails, falls back to seeding a fresh store with demo data.
 *
 * @returns {Object} The parsed mock store object containing labs, users,
 *   members, and invitations.
 */
function loadStore() {
  try {
    const raw = localStorage.getItem(LAB_MOCK_KEY);
    if (raw) return JSON.parse(raw);
  } catch (_) {}
  return seedStore();
}

/**
 * Serializes and persists the given mock store object to localStorage under
 * the key defined by LAB_MOCK_KEY.
 *
 * @param {Object} store - The mock store object to persist.
 * @returns {void}
 */
function saveStore(store) {
  localStorage.setItem(LAB_MOCK_KEY, JSON.stringify(store));
}

/**
 * Creates and persists a fresh mock store pre-populated with two demo labs,
 * two lab directors, and their corresponding memberships.
 *
 * Called on first load or when the stored data cannot be parsed.
 *
 * @returns {Object} The newly seeded store object.
 */
function seedStore() {
  // Seed with two demo labs and a handful of members so the select screen and
  // management page have something to render on first load.
  const labA = uid();
  const labB = uid();
  const directorA = uid();
  const directorB = uid();

  const store = {
    labs: {
      [labA]: {
        lab_id: labA,
        name: "Bilkent Vision & Graphics Lab",
        created_at: isoNow(),
      },
      [labB]: {
        lab_id: labB,
        name: "Human-Computer Interaction Lab",
        created_at: isoNow(),
      },
    },
    users: {
      [directorA]: {
        user_id: directorA,
        full_name: "Prof. Aslı Yılmaz",
        email: "asli@bilkent.edu.tr",
        role: "lab_director",
      },
      [directorB]: {
        user_id: directorB,
        full_name: "Prof. Mehmet Kaya",
        email: "mehmet@bilkent.edu.tr",
        role: "lab_director",
      },
    },
    members: [
      { user_id: directorA, lab_id: labA, is_director: true, joined_at: isoNow() },
      { user_id: directorB, lab_id: labB, is_director: true, joined_at: isoNow() },
    ],
    invitations: [],
  };
  saveStore(store);
  return store;
}

// ─── Helpers ──────────────────────────────────────────────────────────────

/**
 * Generates a new random UUID v4.
 *
 * @returns {string} A UUID v4 string.
 */
function uid() {
  return crypto.randomUUID();
}

/**
 * Returns the current date and time as an ISO 8601 string.
 *
 * @returns {string} Current timestamp in ISO 8601 format.
 */
function isoNow() {
  return new Date().toISOString();
}

/**
 * Generates a random 8-character invitation code from an unambiguous
 * alphabet (excludes I, O, 0, and 1 to avoid visual confusion).
 *
 * @returns {string} An 8-character uppercase alphanumeric code.
 */
function makeCode() {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // no I,O,0,1
  let out = "";
  for (let i = 0; i < 8; i++) out += alphabet[Math.floor(Math.random() * alphabet.length)];
  return out;
}

/**
 * Generates a cryptographically random 36-character hex token suitable for
 * use as a secure invitation token.
 *
 * @returns {string} A 36-character lowercase hexadecimal string.
 */
function makeToken() {
  return Array.from(crypto.getRandomValues(new Uint8Array(18)))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/**
 * Returns a Promise that resolves after a simulated network delay, used to
 * make mock responses feel realistic during development.
 *
 * @param {number} [ms=250] - Duration of the simulated delay in milliseconds.
 * @returns {Promise<void>} A promise that resolves after the specified delay.
 */
function latency(ms = 250) {
  return new Promise((r) => setTimeout(r, ms));
}

/**
 * Retrieves the currently active mock user's ID from localStorage.
 *
 * @returns {string|null} The mock user ID, or null if not set.
 */
function currentUserId() {
  return localStorage.getItem("mock_user_id");
}

/**
 * Retrieves the currently active lab's ID from localStorage.
 *
 * @returns {string|null} The active lab ID, or null if not set.
 */
function activeLabId() {
  return localStorage.getItem("active_lab_id");
}

/**
 * Determines whether the given invitation is still valid and usable.
 *
 * An invitation is considered unusable if it has been revoked, has passed its
 * expiry date, or has reached its maximum number of uses.
 *
 * @param {Object} inv - The invitation object to check.
 * @param {boolean} inv.revoked - Whether the invitation has been revoked.
 * @param {string|null} inv.expires_at - ISO 8601 expiry timestamp, or null for
 *   no expiry.
 * @param {number|null} inv.max_uses - Maximum allowed uses, or null for
 *   unlimited.
 * @param {number} inv.uses_count - Number of times the invitation has been
 *   used.
 * @returns {boolean} True if the invitation can still be used.
 */
function isUsable(inv) {
  if (inv.revoked) return false;
  if (inv.expires_at && new Date(inv.expires_at) < new Date()) return false;
  if (inv.max_uses != null && inv.uses_count >= inv.max_uses) return false;
  return true;
}

/**
 * Mirrors a real /auth/me response payload into the mock store so that mock
 * endpoints (invitations, member list, stats) can locate the user and their
 * labs without requiring real backend endpoints.
 *
 * Performs upserts for the user record and each lab membership — safe to call
 * on every getCurrentUser() invocation. Also keeps the "is_director" flag in
 * sync if it changes on the backend.
 *
 * @param {Object} user - The user profile object returned by /auth/me.
 * @param {string} user.user_id - The user's unique identifier.
 * @param {string} [user.full_name] - The user's display name.
 * @param {string} user.email - The user's email address.
 * @param {string} user.role - The user's role string.
 * @param {Array<Object>} [user.labs=[]] - The user's lab memberships.
 * @returns {void}
 */
function syncMockStoreFromRealUser(user) {
  if (!user?.user_id) return;
  const store = loadStore();

  store.users[user.user_id] = {
    user_id: user.user_id,
    full_name: user.full_name ?? user.email,
    email: user.email,
    role: user.role,
  };

  const nowIso = new Date().toISOString();
  for (const lab of user.labs ?? []) {
    if (!store.labs[lab.lab_id]) {
      store.labs[lab.lab_id] = {
        lab_id: lab.lab_id,
        name: lab.name,
        created_at: nowIso,
      };
    } else {
      store.labs[lab.lab_id].name = lab.name;
    }
    const exists = store.members.some((m) => m.user_id === user.user_id && m.lab_id === lab.lab_id);
    if (!exists) {
      store.members.push({
        user_id: user.user_id,
        lab_id: lab.lab_id,
        is_director: !!lab.is_director,
        joined_at: nowIso,
      });
    } else {
      // Keep director flag in sync if it flipped on the backend.
      for (const m of store.members) {
        if (m.user_id === user.user_id && m.lab_id === lab.lab_id) {
          m.is_director = !!lab.is_director;
        }
      }
    }
  }

  saveStore(store);
  localStorage.setItem("mock_user_id", user.user_id);
}

/**
 * Asserts that the specified user is a director of the given lab. Throws
 * descriptive errors if the user is not a lab member or lacks director
 * privileges.
 *
 * @param {Object} store - The mock store object.
 * @param {string} userId - The ID of the user to check.
 * @param {string} labId - The ID of the lab to check membership for.
 * @returns {void}
 * @throws {Error} If the user is not a member of the lab.
 * @throws {Error} If the user is a member but not the lab director.
 */
function assertDirector(store, userId, labId) {
  const row = store.members.find((m) => m.user_id === userId && m.lab_id === labId);
  if (!row) throw new Error("You are not a member of this lab");
  if (!row.is_director) throw new Error("Only the lab director can perform this action");
}

// ─── Public API ───────────────────────────────────────────────────────────

/**
 * Seeds a mock "current user" record into the store. Called from mock
 * register/login handlers after a new user is created.
 *
 * @param {Object} user - The user object to store.
 * @param {string} user.user_id - Unique identifier for the user.
 * @param {string} user.full_name - The user's display name.
 * @param {string} user.email - The user's email address.
 * @param {string} user.role - The user's role string (e.g. "author").
 * @returns {void}
 */
export function mockSetCurrentUser({ user_id, full_name, email, role }) {
  const store = loadStore();
  store.users[user_id] = { user_id, full_name, email, role };
  saveStore(store);
  localStorage.setItem("mock_user_id", user_id);
}

/**
 * Mock implementation of POST /auth/login. Looks up a user by email (ignores
 * the password). In reviewer mode, unknown emails trigger auto-creation of a
 * demo researcher account for UI development convenience.
 *
 * @async
 * @param {Object} args - Login arguments.
 * @param {string} args.email - The email address to log in with.
 * @param {"reviewer"|"coordinator"} [args.mode="reviewer"] - The login mode.
 *   In coordinator mode the account must already exist and have director
 *   privileges.
 * @returns {Promise<Object>} The user profile object with embedded labs array,
 *   as returned by getCurrentUser().
 * @throws {Error} In coordinator mode, if the email is not found or the
 *   account is not a lab coordinator.
 */
export async function mockLogin({ email, mode = "reviewer" }) {
  await latency(350);
  const store = loadStore();
  let user = Object.values(store.users).find((u) => u.email === email);

  if (mode === "coordinator") {
    if (!user) {
      throw new Error("No coordinator account with that email. Register your lab first.");
    }
    if (user.role !== "lab_director") {
      const memberOfLab = store.members.some((m) => m.user_id === user.user_id && m.is_director);
      if (!memberOfLab) {
        throw new Error("This account is not a lab coordinator.");
      }
    }
  } else if (!user) {
    // Reviewer mode dev convenience: unknown email → auto-create a researcher
    // so the UI can be exercised without pre-seeding accounts.
    const userId = uid();
    user = {
      user_id: userId,
      full_name: email.split("@")[0] || "Demo User",
      email,
      role: "author",
    };
    store.users[userId] = user;
    saveStore(store);
  }

  localStorage.setItem("mock_user_id", user.user_id);
  localStorage.setItem("access_token", "mock." + user.user_id);
  return getCurrentUser();
}

/**
 * Mock implementation of POST /auth/register for the author/researcher flow.
 * Creates a new user in the mock store and sets a mock access token.
 *
 * @async
 * @param {Object} args - Registration details.
 * @param {string} args.full_name - The new user's display name.
 * @param {string} args.email - The new user's email address.
 * @returns {Promise<Object>} The newly created user's profile with embedded
 *   labs array, as returned by getCurrentUser().
 * @throws {Error} If the email address is already in use.
 */
export async function mockRegister({ full_name, email }) {
  await latency(350);
  const store = loadStore();
  if (Object.values(store.users).some((u) => u.email === email)) {
    throw new Error("Email already in use");
  }
  const userId = uid();
  store.users[userId] = { user_id: userId, full_name, email, role: "author" };
  saveStore(store);
  localStorage.setItem("mock_user_id", userId);
  localStorage.setItem("access_token", "mock." + userId);
  return getCurrentUser();
}

/**
 * Removes the active lab ID from localStorage. Should be called on logout or
 * when the user initiates a "Switch lab" flow.
 *
 * @returns {void}
 */
export function clearActiveLab() {
  localStorage.removeItem("active_lab_id");
}

/**
 * Retrieves the current user's profile, including their list of lab
 * memberships.
 *
 * When a real JWT is present, delegates to the real GET /auth/me endpoint and
 * mirrors the result into the mock store so that mock lab-management endpoints
 * continue to function while those backend endpoints are still being built.
 * Falls back to the in-memory mock store when only a mock token exists.
 *
 * @async
 * @returns {Promise<Object>} The user profile object with a "labs" array
 *   containing the user's memberships, sorted by join date.
 * @throws {Error} If the user is not authenticated or cannot be found in the
 *   mock store.
 */
export async function getCurrentUser() {
  // Real backend path — once a real JWT is stored, delegate to /auth/me.
  // Lab-management endpoints aren't on the backend yet, so mirror the real
  // user + labs into the mock store so createInvitation/removeMember/etc.
  // keep working while those endpoints are being built.
  if (hasRealToken()) {
    const user = await apiRequest("/auth/me");
    syncMockStoreFromRealUser(user);
    return user;
  }

  await latency();
  const store = loadStore();
  const userId = currentUserId();
  if (!userId) throw new Error("Not authenticated");
  const user = store.users[userId];
  if (!user) throw new Error("User not found");

  const labs = store.members
    .filter((m) => m.user_id === userId)
    .map((m) => ({
      lab_id: m.lab_id,
      name: store.labs[m.lab_id]?.name ?? "Unknown",
      is_director: m.is_director,
      joined_at: m.joined_at,
    }))
    .sort((a, b) => a.joined_at.localeCompare(b.joined_at));

  return { ...user, labs };
}

/**
 * Mock implementation of POST /auth/register-coordinator. Creates a new user
 * with the "lab_director" role, a new lab, and a director membership record,
 * then sets a mock access token.
 *
 * @async
 * @param {Object} payload - Registration payload.
 * @param {string} payload.full_name - The coordinator's display name.
 * @param {string} payload.email - The coordinator's email address.
 * @param {string} payload.lab_name - The name of the lab to create.
 * @returns {Promise<Object>} The newly created user's profile with embedded
 *   labs array, as returned by getCurrentUser().
 * @throws {Error} If the email or lab name is already in use.
 */
export async function registerCoordinator(payload) {
  await latency(400);
  const store = loadStore();

  const emailInUse = Object.values(store.users).some((u) => u.email === payload.email);
  if (emailInUse) throw new Error("Email already in use");

  const nameInUse = Object.values(store.labs).some((l) => l.name === payload.lab_name);
  if (nameInUse) throw new Error("Lab name already in use");

  const userId = uid();
  const labId = uid();

  store.users[userId] = {
    user_id: userId,
    full_name: payload.full_name,
    email: payload.email,
    role: "lab_director",
  };
  store.labs[labId] = { lab_id: labId, name: payload.lab_name, created_at: isoNow() };
  store.members.push({ user_id: userId, lab_id: labId, is_director: true, joined_at: isoNow() });

  saveStore(store);
  localStorage.setItem("mock_user_id", userId);
  localStorage.setItem("access_token", "mock." + userId);

  return getCurrentUser();
}

/**
 * Fetches the details and member/paper counts for the currently active lab.
 *
 * @async
 * @returns {Promise<Object>} The active lab's details and aggregate counts.
 * @throws {Error} If the request fails or no active lab is set.
 */
export async function getCurrentLab() {
  return apiRequest("/labs/current");
}

/**
 * Fetches the list of members belonging to the currently active lab.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of lab member objects.
 * @throws {Error} If the request fails or the user lacks permission.
 */
export async function getLabMembers() {
  return apiRequest("/labs/current/members");
}

/**
 * Removes a member from the currently active lab by their user ID. Only
 * callable by the lab director.
 *
 * @async
 * @param {string} userId - The UUID of the member to remove.
 * @returns {Promise<Object>} Empty object on success (204 response).
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function removeLabMember(userId) {
  return apiRequest(`/labs/current/members/${userId}`, { method: "DELETE" });
}

/**
 * Removes the currently authenticated user from the specified lab. This is
 * the self-service "leave lab" action.
 *
 * @async
 * @param {string} labId - The UUID of the lab to leave.
 * @returns {Promise<Object>} Empty object on success (204 response).
 * @throws {Error} If the request fails or the user is not a member of the lab.
 */
export async function leaveLab(labId) {
  return apiRequest(`/auth/users/me/labs/${labId}`, { method: "DELETE" });
}

/**
 * Updates the member type/role of a lab member within the currently active
 * lab. Only callable by the lab director.
 *
 * @async
 * @param {string} userId - The UUID of the member whose role should be
 *   updated.
 * @param {string} memberType - The new member type to assign (e.g. "reviewer",
 *   "author").
 * @returns {Promise<Object>} The updated member object.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function updateMemberType(userId, memberType) {
  return apiRequest(`/labs/current/members/${userId}/role`, {
    method: "PATCH",
    body: JSON.stringify({ member_type: memberType }),
  });
}

/**
 * Updates the general information (e.g. name, description) for the currently
 * active lab. Only callable by the lab director.
 *
 * @async
 * @param {Object} data - Fields to update on the lab record.
 * @returns {Promise<Object>} The updated lab object.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function updateLabInfo(data) {
  return apiRequest("/labs/current/info", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/**
 * Fetches the general settings for the currently active lab.
 *
 * @async
 * @returns {Promise<Object>} The lab settings object.
 * @throws {Error} If the request fails.
 */
export async function getLabSettings() {
  return apiRequest("/labs/current/settings");
}

/**
 * Updates the general settings for the currently active lab.
 *
 * @async
 * @param {Object} data - Settings fields to update.
 * @returns {Promise<Object>} The updated lab settings object.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function updateLabSettings(data) {
  return apiRequest("/labs/current/settings", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/**
 * Fetches the AI provider settings (API key, model, etc.) for the currently
 * active lab.
 *
 * @async
 * @returns {Promise<Object>} The lab AI settings object.
 * @throws {Error} If the request fails.
 */
export async function getLabAISettings() {
  return apiRequest("/labs/current/ai-settings");
}

/**
 * Updates the AI provider settings for the currently active lab.
 *
 * @async
 * @param {Object} data - AI settings fields to update (e.g. api_key, model).
 * @returns {Promise<Object>} The updated AI settings object.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function updateLabAISettings(data) {
  return apiRequest("/labs/current/ai-settings", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/**
 * Sends a test request to validate the AI provider configuration for the
 * currently active lab.
 *
 * @async
 * @param {Object} data - AI settings to test (may differ from the saved
 *   settings).
 * @returns {Promise<Object>} Test result object indicating whether the
 *   configuration is valid.
 * @throws {Error} If the request fails or the configuration is invalid.
 */
export async function testLabAISettings(data) {
  return apiRequest("/labs/current/ai-settings/test", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

/**
 * Submits a paper for AI-assisted review within the currently active lab.
 *
 * @async
 * @param {Object} data - Submission payload (e.g. overleaf_url, paper_id).
 * @returns {Promise<Object>} The created AI review submission job object.
 * @throws {Error} If the request fails.
 */
export async function createLabAIReviewSubmission(data) {
  return apiRequest("/labs/current/ai-review-submissions", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

/**
 * Fetches aggregate statistics (member count, paper count, review counts,
 * etc.) for the currently active lab.
 *
 * @async
 * @returns {Promise<Object>} The lab statistics object.
 * @throws {Error} If the request fails.
 */
export async function getLabStats() {
  return apiRequest("/labs/current/stats");
}

/**
 * Fetches chart/graph data for the currently active lab's dashboard.
 *
 * @async
 * @returns {Promise<Object>} An object containing chart data series for the
 *   lab.
 * @throws {Error} If the request fails.
 */
export async function getLabCharts() {
  return apiRequest("/labs/current/charts");
}

/**
 * Fetches chart/graph data scoped to a specific member of the currently active
 * lab.
 *
 * @async
 * @param {string} userId - The UUID of the lab member whose chart data to
 *   retrieve.
 * @returns {Promise<Object>} An object containing chart data series for the
 *   specified member.
 * @throws {Error} If the request fails or the user is not a member of the lab.
 */
export async function getMemberCharts(userId) {
  return apiRequest(`/labs/current/members/${userId}/charts`);
}

/**
 * Fetches all papers belonging to the currently active lab. Results are never
 * served from the browser cache to ensure freshness.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of paper objects for the active lab.
 * @throws {Error} If the request fails.
 */
export async function getLabPapers() {
  return apiRequest("/labs/current/papers", { cache: "no-store" });
}

/**
 * Fetches the full details of a single paper by its ID.
 *
 * @async
 * @param {string} paperId - The UUID of the paper to retrieve.
 * @returns {Promise<Object>} The paper detail object.
 * @throws {Error} If the paper is not found or the request fails.
 */
export async function getPaperDetails(paperId) {
  return apiRequest(`/auth/papers/${paperId}`);
}

/**
 * Triggers an empirical consistency check for the specified paper via the
 * AI review pipeline.
 *
 * @async
 * @param {string} paperId - The UUID of the paper to check.
 * @returns {Promise<Object>} The job or status object for the triggered check.
 * @throws {Error} If the request fails or the paper is not found.
 */
export async function triggerEmpiricalCheck(paperId) {
  return apiRequest(`/auth/papers/${paperId}/empirical-check`, { method: "POST" });
}

/**
 * Triggers a reference validity check for the specified paper via the AI
 * review pipeline.
 *
 * @async
 * @param {string} paperId - The UUID of the paper to check.
 * @returns {Promise<Object>} The job or status object for the triggered check.
 * @throws {Error} If the request fails or the paper is not found.
 */
export async function triggerReferenceCheck(paperId) {
  return apiRequest(`/auth/papers/${paperId}/check-references`, { method: "POST" });
}

/**
 * Resubmits a paper (e.g. after revisions) with an updated payload.
 *
 * @async
 * @param {string} paperId - The UUID of the paper to resubmit.
 * @param {Object} payload - Resubmission data (e.g. updated overleaf_url or
 *   response to reviewers).
 * @returns {Promise<Object>} The updated paper object.
 * @throws {Error} If the request fails or the paper is not in a resubmittable
 *   state.
 */
export async function resubmitPaper(paperId, payload) {
  return apiRequest(`/auth/papers/${paperId}/resubmit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/**
 * Uploads a feedback file (e.g. annotated PDF) for the specified paper using
 * a multipart form-data request. Manually attaches auth headers since the
 * centralized apiRequest() wrapper sets "Content-Type: application/json" which
 * would break multipart uploads.
 *
 * @async
 * @param {string} paperId - The UUID of the paper to attach feedback to.
 * @param {File} file - The feedback file to upload.
 * @returns {Promise<Object>} The created feedback attachment object.
 * @throws {Error} If the upload fails or the server returns a non-OK status.
 */
export async function uploadFeedbackFile(paperId, file) {
  const formData = new FormData();
  formData.append("file", file);

  const token = localStorage.getItem("access_token");
  const activeLabId = localStorage.getItem("active_lab_id");
  const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api/v1";

  const headers = {
    ...(token && { Authorization: `Bearer ${token}` }),
    ...(activeLabId && { "X-Lab-Id": activeLabId }),
  };

  const response = await fetch(`${API_BASE}/auth/papers/${paperId}/upload-feedback`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || `Error ${response.status} during feedback upload`);
  }
  return await response.json();
}

/**
 * Fetches the list of all available submission venues.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of venue objects.
 * @throws {Error} If the request fails.
 */
export async function getVenues() {
  return apiRequest("/venues");
}

/**
 * Creates a new venue (director/admin action).
 *
 * @async
 * @param {Object} args - Venue details.
 * @param {string} args.name - The venue's display name.
 * @param {string|null} [args.type=null] - The venue type (e.g. "conference",
 *   "journal").
 * @param {string|null} [args.link=null] - URL to the venue's website.
 * @param {boolean} [args.is_ai_recommended=false] - Whether the venue was
 *   suggested by the AI.
 * @returns {Promise<Object>} The newly created venue object.
 * @throws {Error} If the request fails or the caller lacks permission.
 */
export async function createVenue({
  name,
  type = null,
  link = null,
  is_ai_recommended = false,
}) {
  return apiRequest("/venues", {
    method: "POST",
    body: JSON.stringify({ name, type, link, is_ai_recommended }),
  });
}

/**
 * Submits a venue addition request from an author. The request must be
 * approved by a lab coordinator before the venue becomes available.
 *
 * @async
 * @param {Object} args - Venue request details.
 * @param {string} args.name - The requested venue name.
 * @param {string|null} [args.type=null] - The venue type.
 * @param {string|null} [args.link=null] - URL to the venue's website.
 * @param {boolean} [args.is_ai_recommended=false] - Whether the venue was
 *   suggested by the AI.
 * @returns {Promise<Object>} The created venue request object.
 * @throws {Error} If the request fails.
 */
export async function createVenueRequest({
  name,
  type = null,
  link = null,
  is_ai_recommended = false,
}) {
  return apiRequest("/venues/requests", {
    method: "POST",
    body: JSON.stringify({ name, type, link, is_ai_recommended }),
  });
}

/**
 * Fetches all pending venue addition requests for the currently active lab.
 * Intended for lab coordinators reviewing author-submitted requests.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of venue request objects.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function getLabVenueRequests() {
  return apiRequest("/venues/requests/lab");
}

/**
 * Approves a venue addition request, making the venue available lab-wide.
 *
 * @async
 * @param {string} requestId - The UUID of the venue request to approve.
 * @returns {Promise<Object>} The approved venue object.
 * @throws {Error} If the request is not found or the caller lacks permission.
 */
export async function approveVenueRequest(requestId) {
  return apiRequest(`/venues/requests/${requestId}/approve`, { method: "PATCH" });
}

/**
 * Rejects a venue addition request.
 *
 * @async
 * @param {string} requestId - The UUID of the venue request to reject.
 * @returns {Promise<Object>} The updated (rejected) venue request object.
 * @throws {Error} If the request is not found or the caller lacks permission.
 */
export async function rejectVenueRequest(requestId) {
  return apiRequest(`/venues/requests/${requestId}/reject`, { method: "PATCH" });
}

/**
 * Fetches all labs that the currently authenticated user is a member of.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of lab objects the user belongs to.
 * @throws {Error} If the request fails.
 */
export async function getMyLabs() {
  return apiRequest("/labs/my-labs");
}

/**
 * Fetches all active invitations for the currently active lab.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of invitation objects.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function getInvitations() {
  return apiRequest("/labs/current/invitations");
}

/**
 * Creates a new invitation link/code for the currently active lab.
 *
 * @async
 * @param {Object} [options={}] - Optional invitation configuration.
 * @param {number|null} [options.max_uses=null] - Maximum number of times the
 *   invitation can be used, or null for unlimited.
 * @param {number|null} [options.expires_in_days=null] - Number of days until
 *   the invitation expires, or null for no expiry.
 * @param {string} [options.member_type="member"] - The role to assign to users
 *   who join via this invitation.
 * @returns {Promise<Object>} The created invitation object, including the
 *   shareable code and token.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function createInvitation({
  max_uses = null,
  expires_in_days = null,
  member_type = "member",
} = {}) {
  return apiRequest("/labs/current/invitations", {
    method: "POST",
    body: JSON.stringify({ max_uses, expires_in_days, member_type }),
  });
}

/**
 * Revokes (deletes) a lab invitation so it can no longer be used to join the
 * lab.
 *
 * @async
 * @param {string} id - The UUID of the invitation to revoke.
 * @returns {Promise<Object>} Empty object on success (204 response).
 * @throws {Error} If the invitation is not found or the caller lacks director
 *   privileges.
 */
export async function revokeInvitation(id) {
  return apiRequest(`/labs/current/invitations/${id}`, { method: "DELETE" });
}

/**
 * Fetches a preview of the lab and invitation details associated with a token,
 * without requiring authentication. Used on the public join page to show the
 * user what lab they are about to join.
 *
 * @async
 * @param {string} token - The 64-character invitation token from the join URL.
 * @returns {Promise<Object>} Invitation preview data including lab name and
 *   invitation status.
 * @throws {Error} If the token is invalid or expired.
 */
export async function previewInvitation(token) {
  return apiRequest(`/labs/invitations/preview?token=${encodeURIComponent(token)}`);
}

/**
 * Joins a lab using an 8-character invitation code. The code is
 * case-insensitive and will be normalized to uppercase before submission.
 *
 * @async
 * @param {string} code - The 8-character invitation code to redeem.
 * @returns {Promise<Object>} The resulting lab membership object.
 * @throws {Error} If the code is invalid, expired, or has reached its usage
 *   limit.
 */
export async function joinLabByCode(code) {
  return apiRequest("/labs/join-by-code", {
    method: "POST",
    body: JSON.stringify({ code: code.toUpperCase() }),
  });
}

/**
 * Joins a lab using a full invitation token (from a join link URL parameter).
 *
 * @async
 * @param {string} token - The 64-character invitation token to redeem.
 * @returns {Promise<Object>} The resulting lab membership object.
 * @throws {Error} If the token is invalid, expired, or has reached its usage
 *   limit.
 */
export async function joinLabByToken(token) {
  return apiRequest("/labs/join-by-token", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

/**
 * Adds an existing lab member as a co-author on the specified paper.
 *
 * @async
 * @param {string} paperId - The UUID of the paper to add a co-author to.
 * @param {string} userId - The UUID of the lab member to add as a co-author.
 * @returns {Promise<Object>} The updated paper object.
 * @throws {Error} If the request fails or the user is not a lab member.
 */
export async function addMemberCoAuthor(paperId, userId) {
  return apiRequest(`/auth/papers/${paperId}/member-co-authors`, {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });
}

// ─── Assignments & Reviews ───────────────────────────────────────────────

/**
 * Fetches all review assignments belonging to the currently authenticated
 * reviewer.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of assignment objects for the current
 *   user.
 * @throws {Error} If the request fails.
 */
export async function getMyAssignments() {
  return apiRequest("/auth/assignments");
}

/**
 * Fetches all review assignments within the currently active lab. Intended for
 * lab directors/coordinators.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of all assignment objects in the
 *   active lab.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function getLabAssignments() {
  return apiRequest("/auth/assignments/lab");
}

/**
 * Creates a new reviewer assignment, assigning a lab member to review a
 * specific paper. Only callable by the lab director.
 *
 * @async
 * @param {Object} args - Assignment details.
 * @param {string} args.paper_id - The UUID of the paper to assign.
 * @param {string} args.reviewer_id - The UUID of the lab member to assign as
 *   reviewer.
 * @param {string|null} [args.deadline=null] - ISO 8601 deadline for the
 *   review, or null for no deadline.
 * @returns {Promise<Object>} The newly created assignment object.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function createAssignment({ paper_id, reviewer_id, deadline = null }) {
  return apiRequest("/auth/assignments", {
    method: "POST",
    body: JSON.stringify({ paper_id, reviewer_id, deadline }),
  });
}

/**
 * Accepts a review assignment, indicating the reviewer agrees to review the
 * paper.
 *
 * @async
 * @param {string} id - The UUID of the assignment to accept.
 * @returns {Promise<Object>} The updated assignment object.
 * @throws {Error} If the assignment is not found or has already been actioned.
 */
export async function acceptAssignment(id) {
  return apiRequest(`/auth/assignments/${id}/accept`, { method: "PATCH" });
}

/**
 * Force-reassigns a declined assignment, overriding the reviewer's decline.
 * Only callable by the lab coordinator.
 *
 * @async
 * @param {string} id - The UUID of the declined assignment to force-reassign.
 * @returns {Promise<Object>} The updated assignment object.
 * @throws {Error} If the assignment is not found or the caller lacks director
 *   privileges.
 */
export async function forceAssignReviewer(id) {
  return apiRequest(`/auth/assignments/${id}/force`, { method: "PATCH" });
}

/**
 * Declines a review assignment with a mandatory reason and optional additional
 * comments.
 *
 * @async
 * @param {string} id - The UUID of the assignment to decline.
 * @param {Object} args - Decline details.
 * @param {string} args.reason - The reason for declining the assignment.
 * @param {string|null} [args.comments=null] - Optional additional comments for
 *   the director.
 * @returns {Promise<Object>} The updated assignment object.
 * @throws {Error} If the assignment is not found or has already been actioned.
 */
export async function declineAssignment(id, { reason, comments = null }) {
  return apiRequest(`/auth/assignments/${id}/decline`, {
    method: "PATCH",
    body: JSON.stringify({ reason, comments }),
  });
}

/**
 * Submits a deadline extension request for the given assignment.
 *
 * @async
 * @param {string} id - The UUID of the assignment for which to request an
 *   extension.
 * @param {Object} args - Extension request details.
 * @param {string} args.reason - The reason for requesting more time.
 * @param {number} args.days - Number of additional days requested.
 * @returns {Promise<Object>} The created extension request object.
 * @throws {Error} If the assignment is not found or the request fails.
 */
export async function requestExtension(id, { reason, days }) {
  return apiRequest(`/auth/assignments/${id}/extension`, {
    method: "POST",
    body: JSON.stringify({ reason, days }),
  });
}

/**
 * Accepts a reviewer's deadline extension request and sets the new deadline.
 * Only callable by the lab director.
 *
 * @async
 * @param {string} id - The UUID of the assignment whose extension to accept.
 * @param {Object} args - Acceptance details.
 * @param {string} args.new_deadline - ISO 8601 string for the new deadline.
 * @returns {Promise<Object>} The updated assignment object with the new
 *   deadline.
 * @throws {Error} If the assignment or extension request is not found, or the
 *   caller lacks director privileges.
 */
export async function acceptExtension(id, { new_deadline }) {
  return apiRequest(`/auth/assignments/${id}/extension/accept`, {
    method: "PATCH",
    body: JSON.stringify({ new_deadline }),
  });
}

/**
 * Rejects a reviewer's deadline extension request.
 * Only callable by the lab director.
 *
 * @async
 * @param {string} id - The UUID of the assignment whose extension to reject.
 * @returns {Promise<Object>} The updated assignment object.
 * @throws {Error} If the assignment or extension request is not found, or the
 *   caller lacks director privileges.
 */
export async function rejectExtension(id) {
  return apiRequest(`/auth/assignments/${id}/extension/reject`, {
    method: "PATCH",
  });
}

/**
 * Submits a completed review for the given assignment.
 *
 * @async
 * @param {string} assignmentId - The UUID of the assignment being reviewed.
 * @param {Object} args - Review submission payload.
 * @param {number} args.score - Numeric score awarded to the paper.
 * @param {string|null} [args.comments=null] - Public comments visible to the
 *   author.
 * @param {string|null} [args.confidential_remarks=null] - Remarks visible only
 *   to the director.
 * @param {string} args.recommendation - The reviewer's recommendation (e.g.
 *   "accept", "reject", "major_revision").
 * @returns {Promise<Object>} The created review object.
 * @throws {Error} If the assignment is not found, the review is already
 *   submitted, or the request fails.
 */
export async function submitReview(
  assignmentId,
  { score, comments = null, confidential_remarks = null, recommendation }
) {
  return apiRequest(`/auth/assignments/${assignmentId}/review`, {
    method: "POST",
    body: JSON.stringify({ score, comments, confidential_remarks, recommendation }),
  });
}

/**
 * Fetches the submitted review for the given assignment.
 *
 * @async
 * @param {string} assignmentId - The UUID of the assignment whose review to
 *   retrieve.
 * @returns {Promise<Object>} The review object.
 * @throws {Error} If no review exists for the assignment or the request fails.
 */
export async function getReview(assignmentId) {
  return apiRequest(`/auth/assignments/${assignmentId}/review`);
}

/**
 * Fetches the list of evaluation questions used when authors evaluate their
 * reviewers.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of evaluation question objects.
 * @throws {Error} If the request fails.
 */
export async function getEvaluationQuestions() {
  return apiRequest("/auth/evaluation-questions");
}

/**
 * Fetches the list of reviewers that the author of the given paper is eligible
 * to evaluate (i.e., reviewers who have submitted their reviews).
 *
 * @async
 * @param {string} paperId - The UUID of the paper whose reviewers to list.
 * @returns {Promise<Array<Object>>} Array of reviewer objects eligible for
 *   evaluation.
 * @throws {Error} If the paper is not found or the request fails.
 */
export async function getReviewersToEvaluate(paperId) {
  return apiRequest(`/auth/papers/${paperId}/reviewers-to-evaluate`);
}

/**
 * Submits an author evaluation of a reviewer for the given paper.
 *
 * @async
 * @param {string} paperId - The UUID of the paper being reviewed.
 * @param {Object} args - Evaluation payload.
 * @param {string} args.reviewer_id - The UUID of the reviewer being evaluated.
 * @param {Object} args.scores - Map of question ID to numeric score.
 * @param {string|null} [args.comments=null] - Optional free-text feedback for
 *   the reviewer.
 * @returns {Promise<Object>} The created evaluation object.
 * @throws {Error} If the evaluation has already been submitted or the request
 *   fails.
 */
export async function submitEvaluation(paperId, { reviewer_id, scores, comments = null }) {
  return apiRequest(`/auth/papers/${paperId}/evaluations`, {
    method: "POST",
    body: JSON.stringify({ reviewer_id, scores, comments }),
  });
}

/**
 * Fetches the custom evaluation questions configured for the currently active
 * lab. Intended for lab coordinators managing the reviewer evaluation form.
 *
 * @async
 * @returns {Promise<Array<Object>>} Array of lab-specific evaluation question
 *   objects.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function getLabEvaluationQuestions() {
  return apiRequest("/auth/labs/evaluation-questions");
}

/**
 * Adds a new evaluation question to the currently active lab's reviewer
 * evaluation form. Only callable by the lab coordinator.
 *
 * @async
 * @param {string} question_text - The text of the evaluation question to add.
 * @param {number} [max_score=5] - The maximum numeric score for this question.
 * @returns {Promise<Object>} The newly created evaluation question object.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function addLabEvaluationQuestion(question_text, max_score = 5) {
  return apiRequest("/auth/labs/evaluation-questions", {
    method: "POST",
    body: JSON.stringify({ question_text, max_score }),
  });
}

/**
 * Deletes a specific evaluation question from the currently active lab's
 * reviewer evaluation form. Only callable by the lab coordinator.
 *
 * @async
 * @param {string} questionId - The UUID of the evaluation question to delete.
 * @returns {Promise<Object>} Empty object on success (204 response).
 * @throws {Error} If the question is not found or the caller lacks director
 *   privileges.
 */
export async function deleteLabEvaluationQuestion(questionId) {
  return apiRequest(`/auth/labs/evaluation-questions/${questionId}`, { method: "DELETE" });
}

/**
 * Resets the currently active lab's evaluation questions back to the system
 * defaults, removing any custom questions. Only callable by the lab
 * coordinator.
 *
 * @async
 * @returns {Promise<Object>} The reset list of default evaluation question
 *   objects.
 * @throws {Error} If the request fails or the caller lacks director privileges.
 */
export async function resetLabEvaluationQuestions() {
  return apiRequest("/auth/labs/evaluation-questions/reset", { method: "POST" });
}

// ─── Serialization ────────────────────────────────────────────────────────

/**
 * Serializes a raw invitation record from the mock store into the shape
 * expected by the frontend, adding a computed "invite_url" and "is_usable"
 * flag.
 *
 * @param {Object} inv - The raw invitation object from the mock store.
 * @param {string} inv.id - The invitation's unique identifier.
 * @param {string} inv.code - The 8-character join code.
 * @param {string} inv.token - The 64-character join token.
 * @param {string} inv.created_at - ISO 8601 creation timestamp.
 * @param {string|null} inv.expires_at - ISO 8601 expiry timestamp, or null.
 * @param {number|null} inv.max_uses - Maximum allowed uses, or null.
 * @param {number} inv.uses_count - Number of times the invitation has been
 *   used.
 * @param {boolean} inv.revoked - Whether the invitation has been revoked.
 * @returns {Object} The serialized invitation object with an "invite_url" and
 *   "is_usable" field added.
 */
function serializeInvitation(inv) {
  return {
    id: inv.id,
    code: inv.code,
    token: inv.token,
    invite_url: `${FRONTEND_BASE}/?join=${inv.token}`,
    created_at: inv.created_at,
    expires_at: inv.expires_at,
    max_uses: inv.max_uses,
    uses_count: inv.uses_count,
    revoked: inv.revoked,
    is_usable: isUsable(inv),
  };
}
