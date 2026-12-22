<script setup lang="ts">
/** `dense` fits more short figures on one line. */
defineProps<{ dense?: boolean }>();
</script>

<template>
  <div class="stat-row" :class="{ 'stat-row--dense': dense }"><slot /></div>
</template>

<style scoped>
.stat-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 24px 20px;
}
.stat-row--dense {
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
}
</style>
