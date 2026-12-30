import { reactive } from 'vue'
import { api } from './api'

/** Меню текущего пользователя (отдаёт gateway с учётом прав из токена). */
export const menu = reactive({ items: [], loading: false, error: '' })

export async function loadMenu() {
  menu.loading = true
  menu.error = ''
  try {
    const data = await api.menu()
    menu.items = data.items || []
  } catch (e) {
    menu.error = e.message
    menu.items = []
  } finally {
    menu.loading = false
  }
}

export function menuItem(app) {
  return menu.items.find((i) => i.app === app) || null
}
