// Подсказки по полям для универсальной таблицы и формы.
// Колонки берутся из данных, которые вернуло приложение; здесь только
// подписи, типы ввода и значения по умолчанию для известных ключей.
export const FIELD_HINTS = {
  id: { label: 'ID', readonly: true, narrow: true },
  title: { label: 'Название', required: true },
  description: { label: 'Описание', textarea: true, wide: true },
  body: { label: 'Содержимое', textarea: true, wide: true },
  status: { label: 'Статус', select: ['active', 'draft', 'maintenance', 'disabled'] },
  hostname: { label: 'Имя устройства', required: true },
  ip: { label: 'IP-адрес' },
  device_type: { label: 'Тип устройства', select: ['router', 'switch', 'firewall', 'server', 'other'] },
  location: { label: 'Расположение' },
  owner: { label: 'Владелец' },
  created_at: { label: 'Создано', readonly: true },
  updated_at: { label: 'Обновлено', readonly: true },
}

export const STATUS_LABELS = {
  active: 'активен',
  draft: 'черновик',
  maintenance: 'обслуживание',
  disabled: 'отключён',
}

// Колонки для пустой таблицы, пока нет ни одной записи.
export const FALLBACK_FIELDS = {
  docs: ['title', 'status'],
  nets: ['hostname', 'ip', 'device_type', 'location', 'status'],
}

export function hint(key) {
  return FIELD_HINTS[key] || { label: key }
}

export function labelOf(key) {
  return FIELD_HINTS[key]?.label || key
}

/** Ключи всех записей в устойчивом порядке: сначала id, остальное — по порядку появления. */
export function columnsOf(rows, app) {
  const keys = []
  for (const row of rows) {
    for (const k of Object.keys(row || {})) if (!keys.includes(k)) keys.push(k)
  }
  if (!keys.length) return FALLBACK_FIELDS[app] || ['title', 'status']
  return keys
}

export function formatCell(key, value) {
  if (value === null || value === undefined || value === '') return '—'
  if (key === 'status') return STATUS_LABELS[value] || value
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
