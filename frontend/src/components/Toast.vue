<script setup>
import Icon from './Icon.vue'

defineProps({ text: { type: String, default: '' }, kind: { type: String, default: 'ok' } })
defineEmits(['close'])
</script>

<template>
  <div class="toast" :class="`toast--${kind}`" role="status">
    <Icon :name="kind === 'error' ? 'alert' : 'check'" :size="16" />
    <span>{{ text }}</span>
    <button class="icon-btn" type="button" aria-label="Закрыть" @click="$emit('close')"><Icon name="x" :size="14" /></button>
  </div>
</template>
