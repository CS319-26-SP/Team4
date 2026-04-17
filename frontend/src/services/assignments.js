// ---------------------------------------------------------------------------
// assignments.js — Reviewer-assignment API wrappers for the coordinator flow
// ---------------------------------------------------------------------------
import { apiRequest } from "./api.js";
import { getLabMembers } from "./lab-api.js";

/** GET /auth/assignments/lab — every assignment in the director's lab. */
export async function listLabAssignments() {
  return apiRequest("/auth/assignments/lab");
}

/** GET /labs/current/papers/unassigned — papers still awaiting a reviewer. */
export async function listUnassignedPapers() {
  return apiRequest("/labs/current/papers/unassigned");
}

/**
 * POST /auth/assignments — coordinator assigns a reviewer to a paper.
 * @param {{ paper_id: string, reviewer_id: string, deadline?: string }} payload
 */
export async function createAssignment({ paper_id, reviewer_id, deadline = null }) {
  const body = { paper_id, reviewer_id };
  if (deadline) body.deadline = deadline;
  return apiRequest("/auth/assignments", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/**
 * Lab members eligible to be assigned as reviewers.
 * Directors are excluded (they coordinate; they do not review).
 * Optionally pass `excludeUserIds` to also drop authors of the paper being assigned.
 */
export async function listAssignableReviewers({ excludeUserIds = [] } = {}) {
  const res = await getLabMembers();
  const members = res?.members ?? [];
  const excluded = new Set(excludeUserIds);
  return members
    .filter((m) => !m.is_director)
    .filter((m) => !excluded.has(m.user_id))
    .map((m) => ({
      user_id: m.user_id,
      full_name: m.full_name || m.email,
      email: m.email,
      joined_at: m.joined_at,
    }));
}
