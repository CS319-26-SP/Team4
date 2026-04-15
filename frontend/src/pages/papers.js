// ---------------------------------------------------------------------------
// papers.js — Logic controller for Paper interactions
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";

const PAPERS_ENDPOINT = "/auth/papers";

/**
 * Fetch all papers for the current user.
 * @param {string} role - Optional role filter ("author" or "reviewer")
 * @returns {Promise<Array>} List of papers
 */
export async function fetchPapers(role = null) {
  const query = role ? `?role=${role}` : "";
  return await apiRequest(`${PAPERS_ENDPOINT}${query}`);
}

/**
 * Fetch metadata for a specific paper by its ID.
 * @param {string} paperId
 * @returns {Promise<Object>} Paper details
 */
export async function getPaperById(paperId) {
  return await apiRequest(`${PAPERS_ENDPOINT}/${paperId}`);
}

/**
 * Submit a new draft paper to the system.
 * @param {Object} paperData - Title, description, co_authors, etc.
 * @returns {Promise<Object>} Created paper info
 */
export async function createPaper(paperData) {
  return await apiRequest(PAPERS_ENDPOINT, {
    method: "POST",
    body: JSON.stringify(paperData),
  });
}

/**
 * Update metadata details for an existing draft paper.
 * @param {string} paperId
 * @param {Object} updateData - Modified fields
 * @returns {Promise<Object>} Updated paper info
 */
export async function updatePaperDetails(paperId, updateData) {
  return await apiRequest(`${PAPERS_ENDPOINT}/${paperId}`, {
    method: "PUT",
    body: JSON.stringify(updateData),
  });
}

/**
 * Change the status of a paper (e.g. 'submitted', 'under_review')
 * @param {string} paperId
 * @param {string} status
 * @returns {Promise<Object>} Status update response
 */
export async function updatePaperStatus(paperId, status) {
  return await apiRequest(`${PAPERS_ENDPOINT}/${paperId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

/**
 * Upload a PDF file for a paper.
 * Note: uses standard fetch to handle FormData boundary correctly,
 * effectively bridging what apiRequest does but dropping application/json.
 * @param {string} paperId 
 * @param {File} file 
 * @returns {Promise<Object>} Upload response
 */
export async function uploadPaperFile(paperId, file) {
  const formData = new FormData();
  formData.append("file", file);

  const token = localStorage.getItem("access_token");
  const activeLabId = localStorage.getItem("active_lab_id");
  const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api/v1";

  const headers = {
    ...(token && { Authorization: `Bearer ${token}` }),
    ...(activeLabId && { "X-Lab-Id": activeLabId }),
  };

  const response = await fetch(`${API_BASE}${PAPERS_ENDPOINT}/${paperId}/upload`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || `Error ${response.status} during upload`);
  }

  return await response.json();
}
