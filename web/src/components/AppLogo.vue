<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
    <rect x="4" y="8" width="16" height="11" rx="3.2" />
    <path d="M12 8V5" />
    <circle cx="12" cy="3.6" r="1.1" fill="currentColor" stroke="none" />
    <circle cx="9" cy="13.4" r="1.1" fill="currentColor" stroke="none" />
    <circle cx="15" cy="13.4" r="1.1" fill="currentColor" stroke="none" />
    <path d="M9.2 16.4h5.6" />
  </svg>
</template>

<script setup>
defineProps({ size: { type: [Number, String], default: 20 } })
</script>