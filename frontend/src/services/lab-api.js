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

function loadStore() {
  try {
    const raw = localStorage.getItem(LAB_MOCK_KEY);
    if (raw) return JSON.parse(raw);
  } catch (_) {}
  return seedStore();
}

function saveStore(store) {
  localStorage.setItem(LAB_MOCK_KEY, JSON.stringify(store));
}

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

function uid() {
  return crypto.randomUUID();
}

function isoNow() {
  return new Date().toISOString();
}

function makeCode() {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // no I,O,0,1
  let out = "";
  for (let i = 0; i < 8; i++) out += alphabet[Math.floor(Math.random() * alphabet.length)];
  return out;
}

function makeToken() {
  return Array.from(crypto.getRandomValues(new Uint8Array(18)))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function latency(ms = 250) {
  return new Promise((r) => setTimeout(r, ms));
}

function currentUserId() {
  return localStorage.getItem("mock_user_id");
}

function activeLabId() {
  return localStorage.getItem("active_lab_id");
}

function isUsable(inv) {
  if (inv.revoked) return false;
  if (inv.expires_at && new Date(inv.expires_at) < new Date()) return false;
  if (inv.max_uses != null && inv.uses_count >= inv.max_uses) return false;
  return true;
}

/**
 * Mirror a real /auth/me payload into the mock store so downstream mock
 * endpoints (invitations, member list, stats) can find the user and lab.
 * Safe to call repeatedly — it upserts.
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

function assertDirector(store, userId, labId) {
  const row = store.members.find((m) => m.user_id === userId && m.lab_id === labId);
  if (!row) throw new Error("You are not a member of this lab");
  if (!row.is_director) throw new Error("Only the lab director can perform this action");
}

// ─── Public API ───────────────────────────────────────────────────────────

/** Seed a mock "current user" — called from register/login mock handlers. */
export function mockSetCurrentUser({ user_id, full_name, email, role }) {
  const store = loadStore();
  store.users[user_id] = { user_id, full_name, email, role };
  saveStore(store);
  localStorage.setItem("mock_user_id", user_id);
}

/** POST /auth/login — mock. Looks up user by email, ignores password.
 *  @param {{ email: string, mode?: "reviewer"|"coordinator" }} args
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

/** POST /auth/register — mock (author/researcher branch). */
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

/** Clear active lab — called on logout or "Switch lab". */
export function clearActiveLab() {
  localStorage.removeItem("active_lab_id");
}

/** GET /auth/me — returns current user with embedded labs[] list. */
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

/** POST /auth/register-coordinator — creates user + lab + membership. */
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

/** GET /labs/current — active lab details + counts. */
export async function getCurrentLab() {
  return apiRequest("/labs/current");
}

/** GET /labs/current/members */
export async function getLabMembers() {
  return apiRequest("/labs/current/members");
}

/** DELETE /labs/current/members/{user_id} */
export async function removeLabMember(userId) {
  return apiRequest(`/labs/current/members/${userId}`, { method: "DELETE" });
}

/** DELETE /auth/users/me/labs/{labId} — user removes themselves from a lab */
export async function leaveLab(labId) {
  return apiRequest(`/auth/users/me/labs/${labId}`, { method: "DELETE" });
}

/** PATCH /labs/current/members/{user_id}/role */
export async function updateMemberType(userId, memberType) {
  return apiRequest(`/labs/current/members/${userId}/role`, {
    method: "PATCH",
    body: JSON.stringify({ member_type: memberType }),
  });
}

/** PATCH /labs/current/info */
export async function updateLabInfo(data) {
  return apiRequest("/labs/current/info", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/** GET /labs/current/settings */
export async function getLabSettings() {
  return apiRequest("/labs/current/settings");
}

/** PATCH /labs/current/settings */
export async function updateLabSettings(data) {
  return apiRequest("/labs/current/settings", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/** GET /labs/current/ai-settings */
export async function getLabAISettings() {
  return apiRequest("/labs/current/ai-settings");
}

/** PATCH /labs/current/ai-settings */
export async function updateLabAISettings(data) {
  return apiRequest("/labs/current/ai-settings", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/** POST /labs/current/ai-settings/test */
export async function testLabAISettings(data) {
  return apiRequest("/labs/current/ai-settings/test", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

/** POST /labs/current/ai-review-submissions */
export async function createLabAIReviewSubmission(data) {
  return apiRequest("/labs/current/ai-review-submissions", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

/** GET /labs/current/stats */
export async function getLabStats() {
  return apiRequest("/labs/current/stats");
}

/** GET /labs/current/charts */
export async function getLabCharts() {
  return apiRequest("/labs/current/charts");
}

/** GET /labs/current/members/{userId}/charts */
export async function getMemberCharts(userId) {
  return apiRequest(`/labs/current/members/${userId}/charts`);
}

/** GET /labs/current/papers */
export async function getLabPapers() {
  return apiRequest("/labs/current/papers", { cache: "no-store" });
}

/** GET /auth/papers/{paper_id} */
export async function getPaperDetails(paperId) {
  return apiRequest(`/auth/papers/${paperId}`);
}

/** POST /auth/papers/{paper_id}/empirical-check */
export async function triggerEmpiricalCheck(paperId) {
  return apiRequest(`/auth/papers/${paperId}/empirical-check`, { method: "POST" });
}

/** POST /auth/papers/{paper_id}/check-references */
export async function triggerReferenceCheck(paperId) {
  return apiRequest(`/auth/papers/${paperId}/check-references`, { method: "POST" });
}

/** POST /auth/papers/{paperId}/resubmit */
export async function resubmitPaper(paperId, payload) {
  return apiRequest(`/auth/papers/${paperId}/resubmit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/** POST /auth/papers/{paperId}/upload-feedback — multipart upload */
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

/** GET /venues */
export async function getVenues() {
  return apiRequest("/venues");
}

/** POST /venues */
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

/** POST /venues/requests — author submits a venue addition request */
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

/** GET /venues/requests/lab — coordinator lists pending requests */
export async function getLabVenueRequests() {
  return apiRequest("/venues/requests/lab");
}

/** PATCH /venues/requests/{id}/approve */
export async function approveVenueRequest(requestId) {
  return apiRequest(`/venues/requests/${requestId}/approve`, { method: "PATCH" });
}

/** PATCH /venues/requests/{id}/reject */
export async function rejectVenueRequest(requestId) {
  return apiRequest(`/venues/requests/${requestId}/reject`, { method: "PATCH" });
}

/** GET /labs/my-labs */
export async function getMyLabs() {
  return apiRequest("/labs/my-labs");
}

/** GET /labs/current/invitations */
export async function getInvitations() {
  return apiRequest("/labs/current/invitations");
}

/** POST /labs/current/invitations */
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

/** DELETE /labs/current/invitations/{id} */
export async function revokeInvitation(id) {
  return apiRequest(`/labs/current/invitations/${id}`, { method: "DELETE" });
}

/** GET /labs/invitations/preview?token=... — unauthenticated. */
export async function previewInvitation(token) {
  return apiRequest(`/labs/invitations/preview?token=${encodeURIComponent(token)}`);
}

/** POST /labs/join-by-code */
export async function joinLabByCode(code) {
  return apiRequest("/labs/join-by-code", {
    method: "POST",
    body: JSON.stringify({ code: code.toUpperCase() }),
  });
}

/** POST /labs/join-by-token */
export async function joinLabByToken(token) {
  return apiRequest("/labs/join-by-token", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

/** POST /auth/papers/{paperId}/member-co-authors — add a lab member as co-author */
export async function addMemberCoAuthor(paperId, userId) {
  return apiRequest(`/auth/papers/${paperId}/member-co-authors`, {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });
}

// ─── Assignments & Reviews ───────────────────────────────────────────────

/** GET /auth/assignments — reviewer's own assignments */
export async function getMyAssignments() {
  return apiRequest("/auth/assignments");
}

/** GET /auth/assignments/lab — all assignments in director's lab */
export async function getLabAssignments() {
  return apiRequest("/auth/assignments/lab");
}

/** POST /auth/assignments — director assigns reviewer to paper */
export async function createAssignment({ paper_id, reviewer_id, deadline = null }) {
  return apiRequest("/auth/assignments", {
    method: "POST",
    body: JSON.stringify({ paper_id, reviewer_id, deadline }),
  });
}

/** PATCH /auth/assignments/{id}/accept */
export async function acceptAssignment(id) {
  return apiRequest(`/auth/assignments/${id}/accept`, { method: "PATCH" });
}

/** PATCH /auth/assignments/{id}/force — coordinator force-reassigns a declined assignment */
export async function forceAssignReviewer(id) {
  return apiRequest(`/auth/assignments/${id}/force`, { method: "PATCH" });
}

/** PATCH /auth/assignments/{id}/decline */
export async function declineAssignment(id, { reason, comments = null }) {
  return apiRequest(`/auth/assignments/${id}/decline`, {
    method: "PATCH",
    body: JSON.stringify({ reason, comments }),
  });
}

/** POST /auth/assignments/{id}/extension */
export async function requestExtension(id, { reason, days }) {
  return apiRequest(`/auth/assignments/${id}/extension`, {
    method: "POST",
    body: JSON.stringify({ reason, days }),
  });
}

/** PATCH /auth/assignments/{id}/extension/accept */
export async function acceptExtension(id, { new_deadline }) {
  return apiRequest(`/auth/assignments/${id}/extension/accept`, {
    method: "PATCH",
    body: JSON.stringify({ new_deadline }),
  });
}

/** PATCH /auth/assignments/{id}/extension/reject */
export async function rejectExtension(id) {
  return apiRequest(`/auth/assignments/${id}/extension/reject`, {
    method: "PATCH",
  });
}

/** POST /auth/assignments/{id}/review */
export async function submitReview(
  assignmentId,
  { score, comments = null, confidential_remarks = null, recommendation }
) {
  return apiRequest(`/auth/assignments/${assignmentId}/review`, {
    method: "POST",
    body: JSON.stringify({ score, comments, confidential_remarks, recommendation }),
  });
}

/** GET /auth/assignments/{id}/review */
export async function getReview(assignmentId) {
  return apiRequest(`/auth/assignments/${assignmentId}/review`);
}

/** GET /auth/evaluation-questions */
export async function getEvaluationQuestions() {
  return apiRequest("/auth/evaluation-questions");
}

/** GET /auth/papers/{paperId}/reviewers-to-evaluate */
export async function getReviewersToEvaluate(paperId) {
  return apiRequest(`/auth/papers/${paperId}/reviewers-to-evaluate`);
}

/** POST /auth/papers/{paperId}/evaluations */
export async function submitEvaluation(paperId, { reviewer_id, scores, comments = null }) {
  return apiRequest(`/auth/papers/${paperId}/evaluations`, {
    method: "POST",
    body: JSON.stringify({ reviewer_id, scores, comments }),
  });
}

/** GET /auth/labs/evaluation-questions — coordinator */
export async function getLabEvaluationQuestions() {
  return apiRequest("/auth/labs/evaluation-questions");
}

/** POST /auth/labs/evaluation-questions — coordinator */
export async function addLabEvaluationQuestion(question_text, max_score = 5) {
  return apiRequest("/auth/labs/evaluation-questions", {
    method: "POST",
    body: JSON.stringify({ question_text, max_score }),
  });
}

/** DELETE /auth/labs/evaluation-questions/{id} — coordinator */
export async function deleteLabEvaluationQuestion(questionId) {
  return apiRequest(`/auth/labs/evaluation-questions/${questionId}`, { method: "DELETE" });
}

/** POST /auth/labs/evaluation-questions/reset — coordinator */
export async function resetLabEvaluationQuestions() {
  return apiRequest("/auth/labs/evaluation-questions/reset", { method: "POST" });
}

// ─── Serialization ────────────────────────────────────────────────────────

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
