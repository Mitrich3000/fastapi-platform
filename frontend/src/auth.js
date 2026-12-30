import { reactive } from 'vue'

const TOKEN_KEY = 'platform_token'
const NAME_KEY = 'platform_display_name'

/** Декодирует payload JWT (только для подсказок интерфейса; доступ решает бэкенд). */
function decode(token) {
  try {
    const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(part))
  } catch {
    return {}
  }
}

export const auth = reactive({
  token: localStorage.getItem(TOKEN_KEY) || '',
  displayName: localStorage.getItem(NAME_KEY) || '',
  perms: [],
  username: '',
  loggedIn: false,
  refresh() {
    const payload = this.token ? decode(this.token) : {}
    this.perms = Array.isArray(payload.perms) ? payload.perms : []
    this.username = payload.sub || ''
    this.loggedIn = Boolean(this.token)
  },
  set(token, displayName) {
    this.token = token
    this.displayName = displayName || ''
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(NAME_KEY, this.displayName)
    this.refresh()
  },
  clear() {
    this.token = ''
    this.displayName = ''
    this.perms = []
    this.username = ''
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(NAME_KEY)
    this.refresh()
  },
  can(code) {
    return this.perms.includes(code)
  },
})

auth.refresh()
