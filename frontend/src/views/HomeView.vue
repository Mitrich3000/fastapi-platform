<script setup>
import { computed } from 'vue'
import Icon from '../components/Icon.vue'
import { auth } from '../auth'
import { menu } from '../menu'

// карточки быстрого доступа — по фактическому меню пользователя
const quick = computed(() => [...menu.items].sort((a, b) => (a.order ?? 100) - (b.order ?? 100)))
</script>

<template>
  <section class="hero">
    <div>
      <h2>Здравствуйте, {{ auth.displayName || auth.username }}!</h2>
      <p>Вам доступно приложений: {{ menu.items.length }}.</p>
    </div>
  </section>

  <div v-if="quick.length" class="cards">
    <router-link v-for="item in quick" :key="item.app" class="card card--link" :to="`/app/${item.app}`">
      <Icon :name="item.icon" :size="22" />
      <strong>{{ item.title }}</strong>
      <span>Открыть →</span>
    </router-link>
    <router-link v-if="auth.can('admin.panel')" class="card card--link" to="/admin">
      <Icon name="shield" :size="22" />
      <strong>Администрирование</strong>
      <span>Пользователи, группы, права →</span>
    </router-link>
  </div>
  <div v-else class="panel muted">Нет приложений, к которым у вас есть доступ.</div>

  <section class="panel">
    <h3>Ваши права</h3>
    <div class="chips">
      <span v-for="p in auth.perms" :key="p" class="chip">{{ p }}</span>
      <span v-if="!auth.perms.length" class="muted">Прав нет</span>
    </div>
    <p v-if="auth.can('admin.panel')" class="muted small">
      Права выдаются в разделе «Администрирование». Изменения применятся после нового входа пользователя.
    </p>
  </section>
</template>
