<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import ModalDialog from '../components/ModalDialog.vue'
import { api, ApiError } from '../api'
import { auth } from '../auth'
import { menuItem } from '../menu'
import { columnsOf, formatCell, hint, labelOf } from '../fields'

const props = defineProps({ app: { type: String, required: true } })

const rows = ref([])
const loading = ref(false)
const error = ref('')
const search = ref('')
const formError = ref('')
const modal = ref(null) // { mode: 'edit' | 'delete' | 'create', row, form }

const item = computed(() => menuItem(props.app))
const canEdit = computed(() => auth.can(`${props.app}.edit`))
const columns = computed(() => columnsOf(rows.value, props.app))
const editable = computed(() => columns.value.filter((k) => !hint(k).readonly))

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return rows.value
  return rows.value.filter((r) => columns.value.some((k) => String(r[k] ?? '').toLowerCase().includes(q)))
})

async function load() {
  if (!item.value) return
  loading.value = true
  error.value = ''
  try {
    rows.value = await api.list(item.value.api)
  } catch (e) {
    error.value = e.message
    rows.value = []
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => item.value?.api, load)

function optionList(key) {
  const base = hint(key).select || []
  const extra = rows.value.map((r) => r[key]).filter((v) => v && !base.includes(v))
  return [...base, ...new Set(extra)]
}

function openCreate() {
  const form = {}
  for (const k of editable.value) form[k] = hint(k).select?.[0] ?? ''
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

async function save() {
  const body = {}
  for (const k of editable.value) {
    let v = modal.value.form[k]
    if (v === undefined || v === null) v = ''
    body[k] = typeof v === 'string' ? v.trim() : v
  }
  formError.value = ''
  try {
    if (modal.value.mode === 'create') await api.create(item.value.api, body)
    else await api.update(item.value.api, modal.value.row.id, body)
    modal.value = null
    await load()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : 'Не удалось сохранить'
  }
}

async function remove() {
  formError.value = ''
  try {
    await api.remove(item.value.api, modal.value.row.id)
    modal.value = null
    await load()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : 'Не удалось удалить'
  }
}
</script>

<template>
  <div v-if="!item" class="panel">
    <Icon name="alert" :size="18" />
    <p>У вас нет доступа к приложению «{{ app }}» либо оно не зарегистрировано.</p>
  </div>

  <div v-else class="page">
    <div class="toolbar">
      <input v-model="search" class="input search" type="search" placeholder="Поиск…" />
      <div class="toolbar__actions">
        <button class="btn" type="button" @click="load"><Icon name="refresh" :size="16" /> Обновить</button>
        <button v-if="canEdit" class="btn btn--primary" type="button" @click="openCreate">
          <Icon name="plus" :size="16" /> Добавить
        </button>
      </div>
    </div>

    <p v-if="error" class="alert alert--error"><Icon name="alert" :size="16" /> {{ error }}</p>

    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th v-for="k in columns" :key="k" :class="{ 'col-narrow': hint(k).narrow }">{{ labelOf(k) }}</th>
            <th v-if="canEdit" class="col-actions">Действия</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading"><td :colspan="columns.length + 1" class="table__empty">Загрузка…</td></tr>
          <tr v-else-if="!filtered.length">
            <td :colspan="columns.length + 1" class="table__empty">
              {{ search ? 'Ничего не найдено' : 'Записей пока нет' }}
            </td>
          </tr>
          <template v-else>
            <tr v-for="row in filtered" :key="row.id">
              <td v-for="k in columns" :key="k">
                <span v-if="k === 'status'" class="badge" :class="`badge--${row[k]}`">{{ formatCell(k, row[k]) }}</span>
                <span v-else :class="{ 'muted mono': k === 'id' }">{{ formatCell(k, row[k]) }}</span>
              </td>
              <td v-if="canEdit" class="col-actions">
                <button class="icon-btn" type="button" title="Изменить" @click="openEdit(row)"><Icon name="edit" :size="16" /></button>
                <button class="icon-btn icon-btn--danger" type="button" title="Удалить" @click="openDelete(row)"><Icon name="trash" :size="16" /></button>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <p class="muted small">Записей: {{ filtered.length }}<template v-if="search"> из {{ rows.length }}</template></p>

    <ModalDialog
      v-if="modal && modal.mode !== 'delete'"
      :title="modal.mode === 'create' ? 'Добавить запись' : 'Изменить запись'"
      @close="modal = null"
    >
      <form id="item-form" class="form" @submit.prevent="save">
        <label v-for="k in editable" :key="k" class="field" :class="{ 'field--wide': hint(k).wide }">
          <span>{{ labelOf(k) }}<b v-if="hint(k).required"> *</b></span>
          <textarea v-if="hint(k).textarea" v-model="modal.form[k]" rows="4" />
          <select v-else-if="hint(k).select" v-model="modal.form[k]">
            <option v-for="opt in optionList(k)" :key="opt" :value="opt">{{ formatCell(k, opt) }}</option>
          </select>
          <input v-else v-model="modal.form[k]" :required="hint(k).required" />
        </label>
      </form>
      <p v-if="formError" class="alert alert--error"><Icon name="alert" :size="16" /> {{ formError }}</p>
      <template #footer>
        <button class="btn" type="button" @click="modal = null">Отмена</button>
        <button class="btn btn--primary" type="submit" form="item-form">Сохранить</button>
      </template>
    </ModalDialog>

    <ModalDialog v-else-if="modal" title="Удалить запись" @close="modal = null">
      <p>
        Удалить запись
        <strong>№ {{ modal.row.id }}<template v-if="modal.row.title"> — «{{ modal.row.title }}»</template><template v-else-if="modal.row.hostname"> — «{{ modal.row.hostname }}»</template></strong>?
        Действие необратимо.
      </p>
      <p v-if="formError" class="alert alert--error"><Icon name="alert" :size="16" /> {{ formError }}</p>
      <template #footer>
        <button class="btn" type="button" @click="modal = null">Отмена</button>
        <button class="btn btn--danger" type="button" @click="remove">Удалить</button>
      </template>
    </ModalDialog>
  </div>
</template>
