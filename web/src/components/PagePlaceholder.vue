<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">{{ title }}</h1>
        <p class="page-desc">{{ desc }}</p>
      </div>
    </div>
    <div class="card placeholder-card">
      <div class="placeholder-icon">
        <component :is="icon" :size="26" :stroke-width="1.8" />
      </div>
      <h3>{{ title }}</h3>
      <p>{{ note }}</p>
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  desc: { type: String, default: '' },
  icon: { type: [Object, Function], required: true },
  note: { type: String, default: '此页面将在后续步骤实现' }
})
</script>