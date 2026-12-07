/* Cliente de la API: fetch con cookies de sesión, token CSRF y errores uniformes. */

let csrfToken = null;

export class ApiError extends Error {
  constructor(status, data) {
    super((data && data.error) || 'Ocurrió un error inesperado.');
    this.status = status;
    this.data = data || {};
  }
}

export function setCsrf(token) {
  csrfToken = token || null;
}

export async function api(method, path, body) {
  const headers = { Accept: 'application/json' };
  const options = { method, headers, credentials: 'same-origin' };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  if (csrfToken && method !== 'GET') headers['X-CSRF-Token'] = csrfToken;

  let response;
  try {
    response = await fetch(path, options);
  } catch (err) {
    throw new ApiError(0, { error: 'No se pudo conectar con el servidor. Revisa tu conexión.' });
  }
  let data = null;
  try {
    data = await response.json();
  } catch (err) {
    data = null;
  }
  if (!response.ok) throw new ApiError(response.status, data);
  if (data && data.csrf) csrfToken = data.csrf;
  return data;
}

export const get = (path) => api('GET', path);
export const post = (path, body = {}) => api('POST', path, body);
export const put = (path, body = {}) => api('PUT', path, body);
export const del = (path) => api('DELETE', path);

/* Rutas del administrador */
export const adminApi = {
  me: () => get('/api/admin/me'),
  signup: (data) => post('/api/admin/signup', data),
  login: (data) => post('/api/admin/login', data),
  logout: () => post('/api/admin/logout'),
  recover: (data) => post('/api/admin/recover', data),
  changePassword: (data) => post('/api/admin/password', data),
  events: () => get('/api/admin/events'),
  createEvent: (data) => post('/api/admin/events', data),
  event: (id) => get(`/api/admin/events/${id}`),
  updateEvent: (id, data) => put(`/api/admin/events/${id}`, data),
  deleteEvent: (id) => del(`/api/admin/events/${id}`),
  setStatus: (id, status) => post(`/api/admin/events/${id}/status`, { status }),
  addParticipants: (id, names) => post(`/api/admin/events/${id}/participants`, { names }),
  updateParticipant: (id, pid, data) => put(`/api/admin/events/${id}/participants/${pid}`, data),
  deleteParticipant: (id, pid) => del(`/api/admin/events/${id}/participants/${pid}`),
  resetAccess: (id, pid) => post(`/api/admin/events/${id}/participants/${pid}/reset-access`),
  createGroup: (id, name) => post(`/api/admin/events/${id}/groups`, { name }),
  renameGroup: (id, gid, name) => put(`/api/admin/events/${id}/groups/${gid}`, { name }),
  deleteGroup: (id, gid) => del(`/api/admin/events/${id}/groups/${gid}`),
  addExclusion: (id, data) => post(`/api/admin/events/${id}/exclusions`, data),
  deleteExclusion: (id, xid) => del(`/api/admin/events/${id}/exclusions/${xid}`),
  checkDraw: (id) => post(`/api/admin/events/${id}/draw/check`),
  draw: (id) => post(`/api/admin/events/${id}/draw`, { confirm: true }),
};

/* Rutas de participantes */
export const participantApi = {
  event: (token) => get(`/api/e/${encodeURIComponent(token)}`),
  register: (token, data) => post(`/api/e/${encodeURIComponent(token)}/register`, data),
  login: (token, data) => post(`/api/e/${encodeURIComponent(token)}/login`, data),
  recover: (token, data) => post(`/api/e/${encodeURIComponent(token)}/recover`, data),
  me: () => get('/api/me'),
  logout: () => post('/api/me/logout'),
  preferences: () => get('/api/me/preferences'),
  savePreferences: (data) => put('/api/me/preferences', data),
  roulette: () => get('/api/me/roulette'),
  reveal: () => post('/api/me/reveal'),
  assignment: () => get('/api/me/assignment'),
  assignmentSeen: () => post('/api/me/assignment/seen'),
};
