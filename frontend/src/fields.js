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
  deleted_at: { label: 'Удалено', readonly: true },

  // Балансировщики (F5)
  net_device_id: { label: 'Устройство', required: true, readonlyOnEdit: true, mono: true },
  fqdn: { label: 'FQDN', required: true, readonlyOnEdit: true, mono: true },
  gtm_pool: { label: 'GTM-пул', required: true, mono: true },
  ltm_vs: { label: 'Виртуальный сервер (LTM)', required: true, readonlyOnEdit: true, mono: true },
  total_connections: { label: 'Соединений', number: true, align: 'right' },
  role: { label: 'Роль', select: ['ACTIVE', 'STANDBY'] },
}

export const ROLE_LABELS = { ACTIVE: 'активный', STANDBY: 'резерв' }

// Скрытые служебные поля: в таблице не показываются, но доступны в форме/данных
export const HIDDEN_KEYS = ['id']
// Поля, значение которых — дата-время: показываются коротко
const DATETIME_KEYS = ['created_at', 'updated_at', 'deleted_at']

// Настройки отдельных приложений (ключ — имя приложения в манифесте)
export const APP_OPTIONS = {
  f5: {
    // записи удаляются мягко: можно показать удалённые и восстановить их
    softDelete: true,
    subtitle: 'Публикации GTM/LTM на балансировщиках F5',
    columns: ['net_device_id', 'fqdn', 'gtm_pool', 'ltm_vs', 'total_connections', 'role', 'updated_at'],
    form: ['net_device_id', 'fqdn', 'ltm_vs', 'gtm_pool', 'total_connections', 'role'],
    searchable: ['fqdn', 'gtm_pool', 'ltm_vs', 'net_device_id'],
  },
}

export const STATUS_LABELS = {
  active: 'активен',
  draft: 'черновик',
  maintenance: 'обслуживание',
  disabled: 'отключён',
}

// Колонки для пустой таблицы, пока нет ни одной записи.
export const FALLBACK_FIELDS = {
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
  const options = APP_OPTIONS[app]
  if (options?.columns) return options.columns
  const keys = []
  for (const row of rows) {
    for (const k of Object.keys(row || {})) if (!keys.includes(k)) keys.push(k)
  }
  const visible = keys.filter((k) => !HIDDEN_KEYS.includes(k))
  if (!visible.length) return (FALLBACK_FIELDS[app] || ['title', 'status']).filter((k) => !HIDDEN_KEYS.includes(k))
  return visible
}

export function formatCell(key, value) {
  if (value === null || value === undefined || value === '') return '—'
  if (key === 'status') return STATUS_LABELS[value] || value
  if (key === 'role') return ROLE_LABELS[value] || value
  if (DATETIME_KEYS.includes(key) && value) return String(value).replace('T', ' ').slice(0, 16)
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
