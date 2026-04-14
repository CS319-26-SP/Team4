// ---------------------------------------------------------------------------
// auth.js — Token storage helpers
// ---------------------------------------------------------------------------

export function getToken() {
  return localStorage.getItem("access_token");
}

export function saveToken(token) {
  localStorage.setItem("access_token", token);
}

export function clearToken() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("selected_lab");
  localStorage.removeItem("active_lab_id");
  localStorage.removeItem("mock_user_id");
}

export function isAuthenticated() {
  return !!getToken();
}
