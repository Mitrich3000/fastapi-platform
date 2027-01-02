<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import ModalDialog from '../components/ModalDialog.vue'
import Toast from '../components/Toast.vue'
import { api, ApiError } from '../api'
import { auth } from '../auth'
import { menuItem } from '../menu'
import { APP_OPTIONS, HIDDEN_KEYS, hint, labelOf, formatCell } from '../fields'

const props = defineProps({ app: { type: String, required: true } })

const rows = ref([])
const loading = ref(true)
const error = ref('')
const search = ref('')
const formError = ref('')
const modal = ref(null) // { mode: 'edit' | 'delete' | 'create', row, form }
const toast = ref(null)
const showDeleted = ref(false)
const sort = ref(null) // { key, dir: 1 | -1 }
const page = ref(1)
const pageSize = ref(10)
const PAGE_SIZES = [10, 25, 50]

const item = computed(() => menuItem(props.app))
const options = computed(() => APP_OPTIONS[props.app] || {})
const canEdit = computed(() => auth.can(`${props.app}.edit`))
const columns = computed(() => columnsOfLocal(rows.value))
const formKeys = computed(() => (options.value.form || columns.value).filter((k) => !hint(k).readonly))
const searchable = computed(() => options.value.searchable || columns.value)

function columnsOfLocal(data) {
  if (options.value.columns) return options.value.columns
  const keys = []
  for (const row of data) for (const k of Object.keys(row || {})) if (!keys.includes(k) && !HIDDEN_KEYS.includes(k)) keys.push(k)
  return keys.length ? keys : ['title', 'status']
}

function recordId(row) {
  return row.id
}

const isDeleted = (row) => Boolean(row.deleted_at)

/* ---------- сортировка, поиск, пагинация (на стороне клиента) ---------- */

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  const list = q
    ? rows.value.filter((r) => searchable.value.some((k) => String(r[k] ?? '').toLowerCase().includes(q)))
    : rows.value
  if (!sort.value) return list
  const { key, dir } = sort.value
  return [...list].sort((a, b) => {
    let cmp
    if (hint(key).number) cmp = Number(a[key] || 0) - Number(b[key] || 0)
    else cmp = String(formatCell(key, a[key])).localeCompare(String(formatCell(key, b[key])), 'ru')
    return cmp * dir
  })
})

const total = computed(() => filtered.value.length)
const pages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const paged = computed(() => filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value))

const rangeLabel = computed(() => {
  if (!total.value) return ''
  const from = (page.value - 1) * pageSize.value + 1
  const to = Math.min(page.value * pageSize.value, total.value)
  return `${from}–${to} из ${total.value}`
})

watch([search, pageSize, showDeleted, () => props.app], () => (page.value = 1))
watch(pages, (n) => { if (page.value > n) page.value = n })

function toggleSort(key) {
  const sortable = !hint(key).readonly || key === 'updated_at'
  if (!sortable) return
  if (sort.value?.key !== key) sort.value = { key, dir: 1 }
  else if (sort.value.dir === 1) sort.value = { key, dir: -1 }
  else sort.value = null
}

function plural(n) {
  const cases = [2, 0, 1, 1, 1, 2]
  return ['запись', 'записи', 'записей'][n % 100 > 4 && n % 100 < 20 ? 2 : cases[n % 10 < 5 ? n % 10 : 5]]
}

function thClass(key) {
  const sortable = !hint(key).readonly || key === 'updated_at'
  return { 'th--sortable': sortable, 'th--active': sort.value?.key === key, 'col-narrow': hint(key).narrow }
}

function tdClass(key) {
  return [hint(key).number ? 'num' : '', hint(key).narrow ? 'col-narrow' : ''].filter(Boolean).join(' ')
}

function optionList(key) {
  const base = hint(key).select || []
  const extra = rows.value.map((r) => r[key]).filter((v) => v && !base.includes(v))
  return [...base, ...new Set(extra)]
}

/* ---------- загрузка ---------- */

async function load() {
  if (!item.value) return
  loading.value = true
  error.value = ''
  try {
    rows.value = await api.list(item.value.api, { include_deleted: options.value.softDelete && showDeleted.value })
  } catch (e) {
    error.value = e.message
    rows.value = []
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => item.value?.api, load)
watch(showDeleted, () => load())

/* ---------- форма ---------- */

function openCreate() {
  const form = {}
  for (const k of formKeys.value) form[k] = hint(k).select ? hint(k).select[0] : hint(k).number ? 0 : ''
  formError.value = ''
  modal.value = { mode: 'create', form }
}

function openEdit(row) {
  formError.value = ''
  modal.value = { mode: 'edit', row, form: { ...row } }
}

function openDelete(row) {
  formError.value = ''
  modal.value = { mode: 'delete', row }
}

function isLocked(key) {
  return modal.value?.mode === 'edit' && hint(key).readonlyOnEdit
}

async function save() {
  const body = {}
  for (const k of formKeys.value) {
    let v = modal.value.form[k]
    if (hint(k).number) v = Number(v)
    body[k] = typeof v === 'string' ? v.trim() : v
  }
  formError.value = ''
  try {
    if (modal.value.mode === 'create') await api.create(item.value.api, body)
    else await api.update(item.value.api, recordId(modal.value.row), body)
    const wasEdit = modal.value.mode === 'edit'
    modal.value = null
    notify(wasEdit ? 'Изменения сохранены' : 'Запись добавлена')
    await load()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : 'Не удалось сохранить'
  }
}

async function remove() {
  formError.value = ''
  try {
    await api.remove(item.value.api, recordId(modal.value.row))
    const wasSoft = options.value.softDelete
    modal.value = null
    notify(wasSoft ? 'Запись помечена как удалённая' : 'Запись удалена')
    await load()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : 'Не удалось удалить'
  }
}

async function restore(row) {
  try {
    await api.restore(item.value.api, recordId(row))
    notify('Запись восстановлена')
    await load()
  } catch (e) {
    notify(e instanceof ApiError ? e.message : 'Не удалось восстановить', 'error')
  }
}

let toastTimer
function notify(text, kind = 'ok') {
  toast.value = { text, kind }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = null), 3500)
}

function recordLabel(row) {
  return row.title || row.hostname || row.fqdn || `№ ${recordId(row)}`
}
</script>

<template>
  <div v-if="!item" class="state state--error">
    <Icon name="alert" :size="20" />
    <div>
      <h3>Нет доступа</h3>
      <p>У приложения «{{ app }}» нет доступа либо оно не зарегистрировано.</p>
    </div>
  </div>

  <div v-else class="page">
    <header class="page__head">
      <div>
        <h2>{{ item.title }}</h2>
        <p v-if="options.subtitle" class="muted">{{ options.subtitle }}</p>
      </div>
      <div class="page__actions">
        <button class="btn" type="button" @click="load"><Icon name="refresh" :size="16" /> Обновить</button>
        <button v-if="canEdit" class="btn btn--primary" type="button" @click="openCreate">
          <Icon name="plus" :size="16" /> Добавить
        </button>
      </div>
    </header>

    <div class="card">
      <div class="toolbar">
        <label class="search-box">
          <Icon name="search" :size="16" />
          <input v-model="search" type="search" placeholder="Поиск…" />
        </label>
        <label v-if="options.softDelete && canEdit" class="toggle">
          <input v-model="showDeleted" type="checkbox" />
          <span class="toggle__track"><span class="toggle__thumb"></span></span>
          Показать удалённые
        </label>
        <span class="toolbar__count">{{ total }} {{ plural(total) }}</span>
      </div>

      <p v-if="error" class="alert alert--error"><Icon name="alert" :size="16" /> {{ error }}</p>

      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th v-for="k in columns" :key="k" :class="thClass(k)" @click="toggleSort(k)">
                <span class="th">
                  {{ labelOf(k) }}
                  <Icon v-if="sort?.key === k" name="chevron" :size="14" class="th__sort" :class="{ 'th__sort--desc': sort.dir === -1 }" />
                </span>
              </th>
              <th v-if="canEdit" class="col-actions"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading">
              <td v-for="i in columns.length + 1" :key="i" class="skeleton"><span></span></td>
            </tr>
            <tr v-else-if="!paged.length">
              <td :colspan="columns.length + 1" class="table__empty">
                <div class="state">
                  <Icon :name="search ? 'search' : item.icon" :size="28" />
                  <h3>{{ search ? 'Ничего не найдено' : error ? 'Не удалось загрузить данные' : 'Записей пока нет' }}</h3>
                  <p>{{ search ? 'Измените запрос или очистите поле поиска.' : 'Добавьте первую запись кнопкой «Добавить».' }}</p>
                  <button v-if="search" class="btn" type="button" @click="search = ''">Очистить поиск</button>
                </div>
              </td>
            </tr>
            <template v-else>
              <tr v-for="row in paged" :key="recordId(row)" :class="{ 'row--deleted': isDeleted(row) }">
                <td v-for="k in columns" :key="k" :class="tdClass(k)">
                  <template v-if="k === 'role'">
                    <span class="badge" :class="`badge--${String(row[k]).toLowerCase()}`">{{ formatCell(k, row[k]) }}</span>
                  </template>
                  <template v-else-if="k === 'status'">
                    <span class="badge" :class="`badge--${row[k]}`">{{ formatCell(k, row[k]) }}</span>
                  </template>
                  <span v-else :class="{ muted: row[k] === null || row[k] === '', mono: hint(k).mono }">{{ formatCell(k, row[k]) }}</span>
                </td>
                <td v-if="canEdit" class="col-actions">
                  <div v-if="!isDeleted(row)" class="row-actions">
                    <button class="icon-btn" type="button" title="Изменить" @click="openEdit(row)"><Icon name="edit" :size="16" /></button>
                    <button class="icon-btn icon-btn--danger" type="button" title="Удалить" @click="openDelete(row)"><Icon name="trash" :size="16" /></button>
                  </div>
                  <button v-else class="btn btn--sm" type="button" title="Вернуть запись" @click="restore(row)">
                    <Icon name="restore" :size="14" /> Восстановить
                  </button>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>

      <footer v-if="!loading && total > 0" class="pager">
        <label class="pager__size">
          Показывать
          <select v-model.number="pageSize">
            <option v-for="n in PAGE_SIZES" :key="n" :value="n">{{ n }}</option>
          </select>
        </label>
        <span class="muted small">{{ rangeLabel }}</span>
        <div class="pager__nav">
          <button class="icon-btn" type="button" title="Предыдущая страница" :disabled="page <= 1" @click="page--"><Icon name="chevron" :size="16" class="rot90ccw" /></button>
          <span class="pager__page">{{ page }} / {{ pages }}</span>
          <button class="icon-btn" type="button" title="Следующая страница" :disabled="page >= pages" @click="page++"><Icon name="chevron" :size="16" class="rot90" /></button>
        </div>
      </footer>
    </div>

    <!-- панель редактирования -->
    <Teleport to="body">
      <Transition name="drawer">
        <div v-if="modal && modal.mode !== 'delete'" class="drawer-overlay" @click.self="modal = null">
          <aside class="drawer" role="dialog" aria-modal="true">
            <header class="drawer__head">
              <div>
                <h3>{{ modal.mode === 'create' ? 'Новая запись' : 'Редактирование' }}</h3>
                <p class="muted small">{{ item.title }}</p>
              </div>
              <button class="icon-btn" type="button" aria-label="Закрыть" @click="modal = null"><Icon name="x" :size="16" /></button>
            </header>
            <form id="item-form" class="drawer__body form" @submit.prevent="save">
              <label v-for="k in formKeys" :key="k" class="field" :class="{ 'field--wide': hint(k).wide || formKeys.length <= 4 }">
                <span>{{ labelOf(k) }}<b v-if="hint(k).required"> *</b></span>
                <textarea v-if="hint(k).textarea" v-model="modal.form[k]" rows="4" />
                <select v-else-if="hint(k).select" v-model="modal.form[k]" :disabled="isLocked(k)">
                  <option v-for="opt in optionList(k)" :key="opt" :value="opt">{{ formatCell(k, opt) }}</option>
                </select>
                <input v-else v-model="modal.form[k]" :type="hint(k).number ? 'number' : 'text'" :required="hint(k).required" :disabled="isLocked(k)" :class="{ mono: hint(k).mono }" />
                <em v-if="isLocked(k)" class="field__note">Ключевое поле: изменить нельзя</em>
              </label>
            </form>
            <p v-if="formError" class="alert alert--error drawer__error"><Icon name="alert" :size="16" /> {{ formError }}</p>
            <footer class="drawer__foot">
              <button class="btn" type="button" @click="modal = null">Отмена</button>
              <button class="btn btn--primary" type="submit" form="item-form"><Icon name="check" :size="16" /> Сохранить</button>
            </footer>
          </aside>
        </div>
      </Transition>
    </Teleport>

    <ModalDialog v-if="modal && modal.mode === 'delete'" title="Удалить запись" @close="modal = null">
      <p>
        Запись <strong>«{{ recordLabel(modal.row) }}»</strong>
        <template v-if="options.softDelete"> будет помечена как удалённая. Данные останутся в базе, запись можно восстановить.</template>
        <template v-else> будет удалена без возможности восстановления.</template>
      </p>
      <p v-if="formError" class="alert alert--error"><Icon name="alert" :size="16" /> {{ formError }}</p>
      <template #footer>
        <button class="btn" type="button" @click="modal = null">Отмена</button>
        <button class="btn btn--danger" type="button" @click="remove">Удалить</button>
      </template>
    </ModalDialog>

    <Toast v-if="toast" :text="toast.text" :kind="toast.kind" @close="toast = null" />
  </div>
</template>
