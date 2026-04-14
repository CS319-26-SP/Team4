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
      [directorA]: { user_id: directorA, full_name: "Prof. Aslı Yılmaz",  email: "asli@bilkent.edu.tr",  role: "lab_director" },
      [directorB]: { user_id: directorB, full_name: "Prof. Mehmet Kaya",  email: "mehmet@bilkent.edu.tr", role: "lab_director" },
    },
    members: [
      { user_id: directorA, lab_id: labA, is_director: true,  joined_at: isoNow() },
      { user_id: directorB, lab_id: labB, is_director: true,  joined_at: isoNow() },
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
    user_id:   user.user_id,
    full_name: user.full_name ?? user.email,
    email:     user.email,
    role:      user.role,
  };

  const nowIso = new Date().toISOString();
  for (const lab of user.labs ?? []) {
    if (!store.labs[lab.lab_id]) {
      store.labs[lab.lab_id] = {
        lab_id:     lab.lab_id,
        name:       lab.name,
        created_at: nowIso,
      };
    } else {
      store.labs[lab.lab_id].name = lab.name;
    }
    const exists = store.members.some(
      (m) => m.user_id === user.user_id && m.lab_id === lab.lab_id,
    );
    if (!exists) {
      store.members.push({
        user_id:     user.user_id,
        lab_id:      lab.lab_id,
        is_director: !!lab.is_director,
        joined_at:   nowIso,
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
      throw new Error("This account is not a lab coordinator.");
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
  await latency();
  const store = loadStore();
  const labId = activeLabId();
  if (!labId) throw new Error("No active lab selected");
  const lab = store.labs[labId];
  if (!lab) throw new Error("Active lab not found");

  const members = store.members.filter((m) => m.lab_id === labId);
  const director = members.find((m) => m.is_director);
  const directorUser = director ? store.users[director.user_id] : null;

  return {
    lab_id: lab.lab_id,
    name: lab.name,
    created_at: lab.created_at,
    member_count: members.length,
    director: directorUser
      ? { user_id: directorUser.user_id, full_name: directorUser.full_name, email: directorUser.email }
      : null,
  };
}

/** GET /labs/current/members */
export async function getLabMembers() {
  await latency();
  const store = loadStore();
  const labId = activeLabId();
  return {
    members: store.members
      .filter((m) => m.lab_id === labId)
      .map((m) => {
        const u = store.users[m.user_id] || {};
        return {
          user_id: m.user_id,
          full_name: u.full_name ?? "Unknown",
          email: u.email ?? "",
          role: u.role ?? "author",
          is_director: m.is_director,
          joined_at: m.joined_at,
        };
      }),
  };
}

/** DELETE /labs/current/members/{user_id} */
export async function removeLabMember(userId) {
  await latency();
  const store = loadStore();
  const labId = activeLabId();
  const me = currentUserId();
  assertDirector(store, me, labId);
  if (userId === me) throw new Error("You cannot remove yourself");
  const row = store.members.find((m) => m.user_id === userId && m.lab_id === labId);
  if (!row) throw new Error("Member not found");
  if (row.is_director) throw new Error("Cannot remove the lab director");
  store.members = store.members.filter((m) => !(m.user_id === userId && m.lab_id === labId));
  saveStore(store);
}

/** GET /labs/current/stats */
export async function getLabStats() {
  await latency();
  const store = loadStore();
  const labId = activeLabId();
  const memberCount = store.members.filter((m) => m.lab_id === labId).length;
  const activeInvites = store.invitations.filter((i) => i.lab_id === labId && isUsable(i)).length;
  return {
    member_count: memberCount,
    pending_reviews: 0,
    total_papers: 0,
    active_invitations: activeInvites,
  };
}

/** GET /labs/current/invitations */
export async function getInvitations() {
  await latency();
  const store = loadStore();
  const labId = activeLabId();
  return {
    invitations: store.invitations
      .filter((i) => i.lab_id === labId)
      .map(serializeInvitation)
      .sort((a, b) => b.created_at.localeCompare(a.created_at)),
  };
}

/** POST /labs/current/invitations */
export async function createInvitation({ max_uses = null, expires_in_days = null } = {}) {
  await latency();
  const store = loadStore();
  const labId = activeLabId();
  const me = currentUserId();
  assertDirector(store, me, labId);

  const inv = {
    id: uid(),
    lab_id: labId,
    code: makeCode(),
    token: makeToken(),
    created_by: me,
    created_at: isoNow(),
    expires_at: expires_in_days
      ? new Date(Date.now() + expires_in_days * 86400000).toISOString()
      : null,
    max_uses,
    uses_count: 0,
    revoked: false,
  };
  store.invitations.push(inv);
  saveStore(store);
  return serializeInvitation(inv);
}

/** DELETE /labs/current/invitations/{id} */
export async function revokeInvitation(id) {
  await latency();
  const store = loadStore();
  const inv = store.invitations.find((i) => i.id === id);
  if (!inv) throw new Error("Invitation not found");
  inv.revoked = true;
  saveStore(store);
}

/** GET /labs/invitations/preview?token=... — unauthenticated. */
export async function previewInvitation(token) {
  await latency();
  const store = loadStore();
  const inv = store.invitations.find((i) => i.token === token);
  if (!inv) throw new Error("Invalid invitation link");
  const lab = store.labs[inv.lab_id];
  const directorRow = store.members.find((m) => m.lab_id === inv.lab_id && m.is_director);
  const director = directorRow ? store.users[directorRow.user_id] : null;
  return {
    lab_name: lab?.name ?? "Unknown",
    director_name: director?.full_name ?? "Unknown",
    is_usable: isUsable(inv),
  };
}

/** POST /labs/join-by-code */
export async function joinLabByCode(code) {
  return joinLab((i) => i.code === code.toUpperCase());
}

/** POST /labs/join-by-token */
export async function joinLabByToken(token) {
  return joinLab((i) => i.token === token);
}

function joinLab(matcher) {
  return (async () => {
    await latency();
    const store = loadStore();
    const me = currentUserId();
    if (!me) throw new Error("Not authenticated");
    const inv = store.invitations.find(matcher);
    if (!inv) throw new Error("Invalid invitation");
    if (!isUsable(inv)) throw new Error("Invitation expired or revoked");
    const already = store.members.find((m) => m.user_id === me && m.lab_id === inv.lab_id);
    if (already) throw new Error("You are already a member of this lab");

    store.members.push({
      user_id: me,
      lab_id: inv.lab_id,
      is_director: false,
      joined_at: isoNow(),
    });
    inv.uses_count += 1;
    saveStore(store);

    const lab = store.labs[inv.lab_id];
    return { lab_id: lab.lab_id, lab_name: lab.name, joined_at: isoNow() };
  })();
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
