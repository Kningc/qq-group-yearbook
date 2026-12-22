<script setup lang="ts">
/** A reported count that opens exactly the messages it counts. */
defineProps<{ count: number; label: string }>();
defineEmits<{ (e: "open"): void }>();
</script>

<template>
  <button
    v-if="count > 0"
    type="button"
    class="evidence"
    :aria-label="`查看原文：${label}，${count} 条`"
    @click="$emit('open')"
  >
    {{ count.toLocaleString() }}
  </button>
  <span v-else>0</span>
</template>

<style scoped>
.evidence {
  padding: 0;
  border: 0;
  background: none;
  color: var(--accent);
  font: inherit;
  font-variant-numeric: tabular-nums;
  text-decoration: underline;
  text-decoration-color: var(--el-color-primary-light-5);
  text-underline-offset: 3px;
  cursor: pointer;
}
.evidence:hover {
  text-decoration-color: currentcolor;
}
</style>
