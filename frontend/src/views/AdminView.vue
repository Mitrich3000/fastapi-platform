<script setup>
import { computed, onMounted, ref } from 'vue'
import Icon from '../components/Icon.vue'
import { api, ApiError } from '../api'
import { auth } from '../auth'
import { menu } from '../menu'

const users = ref([])
const groups = ref([])
const permissions = ref([])
const loading = ref(false)
const error = ref('')
const notice = ref('')
const tab = ref('groups')
const newGroupName = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [u, g, p] = await Promise.all([api.users(), api.groups(), api.permissions()])
    users.value = u.users || []
    groups.value = g.groups || []
    permissions.value = p.permissions || []
    userGroups.value = Object.fromEntries(users.value.map((x) => [x.id, new Set(x.groups)]))
    groupPerms.value = Object.fromEntries(groups.value.map((x) => [x.id, new Set(x.permissions)]))
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
const savingId = ref(null)

// локальные правки, пока администратор не нажал «Сохранить»
const userGroups = ref({}) // id -> Set<string>
const groupPerms = ref({}) // id -> Set<string>

const permCodes = computed(() => permissions.value.map((p) => p.code))
const sortedGroups = computed(() => [...groups.value].sort((a, b) => a.id - b.id))

/** Права, сгруппированные по приложению: [{key, title, icon, perms}] */
const permGroups = computed(() => {
  const appTitle = (key, perm) => {
    if (key === "admin") return "Администрирование"
    const fromMenu = menu.items.find((i) => i.app === key)?.title
    if (fromMenu) return fromMenu
    const cut = (perm?.title || "").split(/:\s*/)
    return cut.length > 1 ? cut[1] : key
  }
  const sections = new Map()
  for (const p of permissions.value) {
    const key = p.app || p.code.split(".")[0] || "other"
    if (!sections.has(key)) sections.set(key, { key, title: "", icon: "shield", perms: [] })
    sections.get(key).perms.push(p)
  }
  for (const section of sections.values()) {
    section.title = appTitle(section.key, section.perms[0])
    section.icon = section.key === "admin" ? "shield" : (menu.items.find((i) => i.app === section.key)?.icon || "folder")
    // сначала права просмотра, затем остальные
    section.perms.sort((x, y) => (x.code.endsWith(".view") ? -1 : 0) - (y.code.endsWith(".view") ? -1 : 0) || x.code.localeCompare(y.code))
  }
  // раздел администрирования — первым, остальные — по названию
  return [...sections.values()].sort((x, y) => (y.key === "admin") - (x.key === "admin") || x.title.localeCompare(y.title))
})

function plural(n, forms) {
  const cases = [2, 0, 1, 1, 1, 2]
  return forms[n % 100 > 4 && n % 100 < 20 ? 2 : cases[n % 10 < 5 ? n % 10 : 5]]
}

const groupUserCount = (g) => users.value.filter((u) => inGroup(u.id, g.name)).length

function originalPerms(gid) {
  return new Set(groups.value.find((g) => g.id === gid)?.permissions || [])
}

const isChanged = (gid, code) => (groupPerms.value[gid]?.has(code) ?? false) !== originalPerms(gid).has(code)
const isDirty = (gid) => permCodes.value.some((code) => isChanged(gid, code))
const dirtyGroups = computed(() => sortedGroups.value.filter((g) => isDirty(g.id)))

function setAll(g, value) {
  const set = groupPerms.value[g.id]
  if (!set) return
  if (value) permCodes.value.forEach((c) => set.add(c))
  else set.clear()
}

async function saveAll() {
  for (const g of dirtyGroups.value) {
    await run(g.id, () => api.setGroupPermissions(g.id, [...(groupPerms.value[g.id] || [])]), `Права группы «${g.name}» обновлены`)
    if (error.value) return
  }
}

const saveUserGroups = (u) =>
  run(u.id, () => api.setUserGroups(u.id, [...(userGroups.value[u.id] || [])]), `Группы пользователя ${u.username} обновлены`)

async function createGroup() {
  const name = newGroupName.value.trim()
  if (!name) return
  await run('new', async () => {
    await api.createGroup(name)
    newGroupName.value = ''
  }, `Группа «${name}» создана`)
}

function toggle(set, value) {
  if (!set) return
  if (set.has(value)) set.delete(value)
  else set.add(value)
}

function flash(text) {
  notice.value = text
  setTimeout(() => (notice.value = ''), 4000)
}

async function run(id, fn, okText) {
  savingId.value = id
  error.value = ''
  try {
    await fn()
    flash(okText)
    await load()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'Не удалось сохранить'
  } finally {
    savingId.value = null
  }
}

onMounted(load)

function hasPerm(gid, code) {
  return groupPerms.value[gid]?.has(code)
}

function inGroup(uid, name) {
  return userGroups.value[uid]?.has(name)
}
</script>

<template>
  <div class="page">
    <p v-if="!auth.can('admin.panel')" class="alert alert--error">Нужен доступ к админке (право admin.panel).</p>

    <p v-if="error" class="alert alert--error"><Icon name="alert" :size="16" /> {{ error }}</p>
    <p v-if="notice" class="alert alert--ok"><Icon name="check" :size="16" /> {{ notice }}</p>

    <div class="tabs">
      <button class="tabs__tab" :class="{ active: tab === 'groups' }" type="button" @click="tab = 'groups'">
        <Icon name="key" :size="16" /> Группы и права
      </button>
      <button class="tabs__tab" :class="{ active: tab === 'users' }" type="button" @click="tab = 'users'">
        <Icon name="users" :size="16" /> Пользователи
      </button>
      <button class="tabs__tab" :class="{ active: tab === 'perms' }" type="button" @click="tab = 'perms'">
        <Icon name="shield" :size="16" /> Все права
      </button>
    </div>

    <p v-if="loading" class="muted">Загрузка…</p>

    <!-- Группы и права: матрица «право × группа» -->
    <section v-else-if="tab === 'groups'" class="panel panel--flush">
      <div class="panel__head">
        <div>
          <h3>Права групп</h3>
          <p class="muted small">Отметка в строке даёт группе это право. Изменения применяются после нового входа пользователя.</p>
        </div>
        <div class="toolbar__actions">
          <button v-if="dirtyGroups.length" class="btn" type="button" @click="load">Отменить</button>
          <button v-if="dirtyGroups.length" class="btn btn--primary" type="button" :disabled="savingId !== null" @click="saveAll">
            <Icon name="check" :size="16" /> Сохранить ({{ dirtyGroups.length }})
          </button>
        </div>
      </div>

      <div v-if="!permGroups.length" class="panel__body muted">Права появятся после регистрации приложений.</div>
      <div v-else class="table-wrap matrix-wrap">
        <table class="table matrix">
          <thead>
            <tr>
              <th class="matrix__perm-col">Право</th>
              <th v-for="g in sortedGroups" :key="g.id" class="matrix__group-col">
                <div class="matrix__group">
                  <span class="matrix__group-name">{{ g.name }}</span>
                  <span v-if="isDirty(g.id)" class="matrix__dirty" title="Есть несохранённые изменения">●</span>
                </div>
                <span class="matrix__count">{{ groupUserCount(g) }} чел.</span>
                <span class="matrix__quick">
                  <button class="link" type="button" @click="setAll(g, true)">все</button>
                  <button class="link" type="button" @click="setAll(g, false)">ничего</button>
                </span>
              </th>
            </tr>
          </thead>
          <tbody>
            <template v-for="section in permGroups" :key="section.key">
              <tr class="matrix__section">
                <td :colspan="sortedGroups.length + 1">
                  <Icon :name="section.icon" :size="16" />
                  <strong>{{ section.title }}</strong>
                  <span class="muted small">{{ section.perms.length }} {{ plural(section.perms.length, ['право', 'права', 'прав']) }}</span>
                </td>
              </tr>
              <tr v-for="perm in section.perms" :key="perm.code">
                <td class="matrix__perm">
                  <div class="matrix__perm-title">{{ perm.title }}</div>
                  <code class="matrix__code">{{ perm.code }}</code>
                </td>
                <td v-for="g in sortedGroups" :key="g.id" class="matrix__cell">
                  <label class="switch" :class="{ 'switch--on': hasPerm(g.id, perm.code), 'switch--changed': isChanged(g.id, perm.code) }">
                    <input
                      type="checkbox"
                      :checked="hasPerm(g.id, perm.code)"
                      :disabled="savingId !== null"
                      @change="toggle(groupPerms[g.id], perm.code)"
                    />
                    <span class="switch__box"><Icon name="check" :size="14" /></span>
                    <span class="visually-hidden">{{ g.name }}: {{ perm.title }}</span>
                  </label>
                </td>
              </tr>
            </template>
          </tbody>
          <tfoot>
            <tr>
              <td class="muted small">Всего прав у группы</td>
              <td v-for="g in sortedGroups" :key="g.id" class="matrix__total">
                {{ groupPerms[g.id]?.size || 0 }}
                <span v-if="isDirty(g.id)" class="matrix__dirty">●</span>
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      <form class="panel__foot" @submit.prevent="createGroup">
        <input v-model="newGroupName" class="input" placeholder="Название новой группы" required />
        <button class="btn btn--primary" type="submit" :disabled="savingId === 'new' || !newGroupName.trim()">
          <Icon name="plus" :size="16" /> Создать группу
        </button>
      </form>
    </section>

    <!-- Пользователи -->
    <section v-else-if="tab === 'users'" class="panel">
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>ID</th><th>Логин</th><th>Имя</th><th>Группы</th><th class="col-actions"></th></tr>
          </thead>
          <tbody>
            <tr v-for="u in users" :key="u.id">
              <td class="muted mono">{{ u.id }}</td>
              <td><strong>{{ u.username }}</strong></td>
              <td>{{ u.display_name || '—' }}</td>
              <td>
                <div class="checks checks--inline">
                  <label v-for="g in sortedGroups" :key="g.id" class="check">
                    <input type="checkbox" :checked="inGroup(u.id, g.name)" @change="toggle(userGroups[u.id], g.name)" />
                    <span>{{ g.name }}</span>
                  </label>
                </div>
              </td>
              <td class="col-actions">
                <button class="btn btn--sm" type="button" :disabled="savingId === u.id" @click="saveUserGroups(u)">Сохранить</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- Все права -->
    <section v-else class="panel">
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>Код</th><th>Название</th><th>Приложение</th></tr></thead>
          <tbody>
            <tr v-for="p in permissions" :key="p.code">
              <td class="mono">{{ p.code }}</td>
              <td>{{ p.title || '—' }}</td>
              <td>{{ p.app || '—' }}</td>
            </tr>
            <tr v-if="!permissions.length"><td colspan="3" class="table__empty">Прав пока нет</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <div class="toolbar__right">
      <button class="btn" type="button" @click="load"><Icon name="refresh" :size="16" /> Обновить</button>
    </div>
  </div>
</template>
