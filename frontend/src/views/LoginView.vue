<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import { api, ApiError } from '../api'
import { auth } from '../auth'

const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
const route = useRoute()
const router = useRouter()

async function submit() {
  error.value = ''
  busy.value = true
  try {
    const data = await api.login(username.value.trim(), password.value)
    auth.set(data.access_token, data.display_name)
    await router.push(typeof route.query.next === 'string' ? route.query.next : '/')
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'Не удалось войти'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login">
    <form class="login__card" @submit.prevent="submit">
      <div class="login__logo"><Icon name="grid" :size="28" /></div>
      <h1>Вход в платформу</h1>
      <p class="login__sub">Введите логин и пароль</p>

      <label class="field">
        <span>Логин</span>
        <input v-model="username" autocomplete="username" autofocus required />
      </label>
      <label class="field">
        <span>Пароль</span>
        <input v-model="password" type="password" autocomplete="current-password" required />
      </label>

      <p v-if="error" class="alert alert--error"><Icon name="alert" :size="16" /> {{ error }}</p>

      <button class="btn btn--primary btn--block" type="submit" :disabled="busy">
        {{ busy ? 'Входим…' : 'Войти' }}
      </button>

      <p class="login__hint">Демо-доступ: admin / admin123, ivan / ivan123</p>
    </form>
  </div>
</template>
