<script setup>
import { computed, onMounted, ref } from 'vue'
import Icon from '../components/Icon.vue'
import { api, ApiError } from '../api'
import { auth } from '../auth'

const users = ref([])
const groups = ref([])
const permissions = ref([])
const loading = ref(false)
const error = ref('')
const notice = ref('')
const tab = ref('groups')
const newGroupName = ref('')
const savingId = ref(null)

// локальные правки, пока администратор не нажал «Сохранить»
const userGroups = ref({}) // id -> Set<string>
const groupPerms = ref({}) // id -> Set<string>

const permCodes = computed(() => permissions.value.map((p) => p.code))
const sortedGroups = computed(() => [...groups.value].sort((a, b) => a.id - b.id))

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

onMounted(load)

function toggle(set, value) {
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

const saveUserGroups = (u) =>
  run(u.id, () => api.setUserGroups(u.id, [...(userGroups.value[u.id] || [])]), `Группы пользователя ${u.username} обновлены`)

const saveGroupPerms = (g) =>
  run(g.id, () => api.setGroupPermissions(g.id, [...(groupPerms.value[g.id] || [])]), `Права группы «${g.name}» обновлены`)

async function createGroup() {
  const name = newGroupName.value.trim()
  if (!name) return
  await run('new', async () => {
    await api.createGroup(name)
    newGroupName.value = ''
  }, `Группа «${name}» создана`)
}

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

    <!-- Группы и права -->
    <section v-else-if="tab === 'groups'" class="panel">
      <form class="toolbar" @submit.prevent="createGroup">
        <input v-model="newGroupName" class="input" placeholder="Название новой группы" required />
        <button class="btn btn--primary" type="submit" :disabled="savingId === 'new' || !newGroupName.trim()">
          <Icon name="plus" :size="16" /> Создать группу
        </button>
      </form>

      <div v-for="g in sortedGroups" :key="g.id" class="group">
        <div class="group__head">
          <h3>{{ g.name }}</h3>
          <span class="muted small">{{ groupPerms[g.id]?.size || 0 }} прав ·
            {{ users.filter((u) => inGroup(u.id, g.name)).length }} пользователей</span>
          <button
            class="btn btn--sm"
            type="button"
            :disabled="savingId === g.id"
            @click="saveGroupPerms(g)"
          >Сохранить</button>
        </div>
        <div class="checks">
          <label v-for="code in permCodes" :key="code" class="check">
            <input
              type="checkbox"
              :checked="hasPerm(g.id, code)"
              @change="toggle(groupPerms[g.id], code)"
            />
            <span>{{ code }}</span>
          </label>
          <span v-if="!permCodes.length" class="muted small">Права появятся после регистрации приложений.</span>
        </div>
      </div>
      <p class="muted small">Права зашиты в токен: пользователь увидит изменения после нового входа.</p>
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
