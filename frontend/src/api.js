import { auth } from './auth'

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `Ошибка ${status}`)
    this.status = status
    this.detail = detail
  }
}

async function request(url, { method = 'GET', body } = {}) {
  const headers = {}
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res
  try {
    res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch {
    throw new ApiError(0, 'Сервер недоступен')
  }
  if (res.status === 401 && auth.token) {
    // токен истёк или отозван — нужен новый вход
    auth.clear()
    throw new ApiError(401, 'Сессия истекла, войдите снова')
  }
  const text = await res.text()
  let data = null
  if (text) {
    try { data = JSON.parse(text) } catch { data = text }
  }
  if (!res.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : `Ошибка ${res.status}`
    throw new ApiError(res.status, detail)
  }
  return data
}

function withQuery(url, params) {
  const q = new URLSearchParams(Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== '' && v !== false))
  return q.size ? `${url}?${q}` : url
}

export const api = {
  login: (username, password) => request('/auth-api/login', { method: 'POST', body: { username, password } }),
  menu: () => request('/api/me/menu'),
  list: (base, params) => request(withQuery(base, params)),
  restore: (base, id) => request(`${base}/${id}/restore`, { method: 'POST' }),
  create: (base, item) => request(base, { method: 'POST', body: item }),
  update: (base, id, item) => request(`${base}/${id}`, { method: 'PUT', body: item }),
  remove: (base, id) => request(`${base}/${id}`, { method: 'DELETE' }),
  users: () => request('/auth-api/admin/users'),
  groups: () => request('/auth-api/admin/groups'),
  permissions: () => request('/auth-api/admin/permissions'),
  setUserGroups: (id, groups) => request(`/auth-api/admin/users/${id}/groups`, { method: 'PUT', body: { groups } }),
  setGroupPermissions: (id, permissions) =>
    request(`/auth-api/admin/groups/${id}/permissions`, { method: 'PUT', body: { permissions } }),
  createGroup: (name) => request('/auth-api/admin/groups', { method: 'POST', body: { name } }),
}
