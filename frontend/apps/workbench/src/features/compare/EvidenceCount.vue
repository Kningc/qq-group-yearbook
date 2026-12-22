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
/* Doubled selector: views style plain buttons, and this one must stay inline text. */
.evidence.evidence {
  min-height: 0;
  padding: 0;
  border: 0;
  background: none;
  color: #0f766e;
  font: inherit;
  font-variant-numeric: tabular-nums;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}
</style>
