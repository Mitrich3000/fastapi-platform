<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import { auth } from '../auth'
import { loadMenu, menu } from '../menu'

const route = useRoute()
const router = useRouter()
const menuOpen = ref(false)

onMounted(loadMenu)

// после выдачи прав нужно войти снова (права зашиты в токен) — перечитываем меню при смене токена
watch(() => auth.token, loadMenu)

const title = computed(() => {
  if (route.name === 'app') return menu.items.find((i) => i.app === route.params.app)?.title || route.params.app
  if (route.name === 'admin') return 'Администрирование'
  return 'Главная'
})

function logout() {
  auth.clear()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="shell">
    <aside class="sidebar" :class="{ 'sidebar--open': menuOpen }">
      <div class="sidebar__brand">
        <Icon name="grid" :size="22" />
        <span>Платформа</span>
      </div>

      <nav class="nav">
        <router-link class="nav__link" to="/" @click="menuOpen = false">
          <Icon name="home" /> <span>Главная</span>
        </router-link>

        <div v-if="menu.loading" class="nav__hint">Загрузка меню…</div>
        <div v-else-if="menu.error" class="nav__hint nav__hint--error">
          <Icon name="alert" :size="16" /> {{ menu.error }}
        </div>
        <div v-else-if="!menu.items.length" class="nav__hint">Нет доступных приложений</div>

        <router-link
          v-for="item in menu.items"
          :key="item.app"
          class="nav__link"
          :to="`/app/${item.app}`"
          :title="item.title"
          @click="menuOpen = false"
        >
          <Icon :name="item.icon" /> <span>{{ item.title }}</span>
        </router-link>

        <router-link v-if="auth.can('admin.panel')" class="nav__link" to="/admin" @click="menuOpen = false">
          <Icon name="shield" /> <span>Администрирование</span>
        </router-link>
      </nav>

      <div class="sidebar__user">
        <div class="sidebar__avatar">{{ (auth.displayName || auth.username || '?').slice(0, 1).toUpperCase() }}</div>
        <div class="sidebar__meta">
          <div class="sidebar__name">{{ auth.displayName || auth.username }}</div>
          <div class="sidebar__login">@{{ auth.username }}</div>
        </div>
        <button class="icon-btn" type="button" title="Выйти" @click="logout">
          <Icon name="logout" />
        </button>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <button class="icon-btn topbar__burger" type="button" aria-label="Меню" @click="menuOpen = !menuOpen"><Icon name="menu" /></button>
        <h1 class="topbar__title">{{ title }}</h1>
      </header>
      <main class="content">
        <router-view />
      </main>
    </div>
  </div>
</template>
