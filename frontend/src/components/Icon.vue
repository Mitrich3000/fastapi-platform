<script setup>
const paths = {
  folder: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z',
  grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  home: 'M3 11 12 4l9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1v-9z',
  shield: 'M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3z',
  plus: 'M12 5v14M5 12h14',
  edit: 'M4 20h4l10-10-4-4L4 16v4zM13 7l4 4',
  trash: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v6M14 11v6',
  logout: 'M10 4H5v16h5M14 8l4 4-4 4M18 12H9',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 20c0-4 4-6 8-6s8 2 8 6',
  users: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2 19c0-3 3-5 7-5s7 2 7 5M17 11a3 3 0 1 0 0-6M22 19c0-2.5-2-4.3-5-4.8',
  key: 'M15 9a3 3 0 1 0-6 0 3 3 0 0 0 6 0zM3 21l9-9M3 21v-3M3 21h3',
  refresh: 'M4 12a8 8 0 0 1 14-5l2 2M20 12a8 8 0 0 1-14 5l-2-2M20 4v5h-5M4 20v-5h5',
  alert: 'M12 4 2 20h20L12 4zM12 10v5M12 18h.01',
  check: 'M5 12l4 4L19 6',
  menu: 'M4 7h16M4 12h16M4 17h16',
  layers: 'M12 3 3 8l9 5 9-5-9-5zM3 13l9 5 9-5M3 18l9 5 9-5',
  chevron: 'M8 10l4 4 4-4',
  restore: 'M4 12a8 8 0 1 0 2.3-5.7M4 4v5h5',
  search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3',
  download: 'M12 4v12M7 11l5 5 5-5M5 20h14',
  x: 'M6 6l12 12M18 6L6 18',
}
defineProps({ name: { type: String, default: 'folder' }, size: { type: Number, default: 18 } })
</script>

<template>
  <svg
    :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
  >
    <path :d="paths[name] || paths.folder" />
  </svg>
</template>
