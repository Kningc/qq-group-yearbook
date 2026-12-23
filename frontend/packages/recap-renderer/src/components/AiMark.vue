<script setup lang="ts">
/** Set after words an AI wrote. The notes at the end of a report say what it means. */
</script>

<template>
  <span class="ai-mark" role="img" aria-label="由 AI 撰写" title="由 AI 撰写">AI</span>
</template>

<style scoped>
.ai-mark {
  display: inline-block;
  margin: 0 2px 0 6px;
  padding: 0 4px;
  border: 1px solid currentColor;
  border-radius: 4px;
  color: var(--muted, var(--ink-3));
  font-family: var(--font-body, inherit);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.06em;
  line-height: 14px;
  text-indent: 0.06em;
  vertical-align: 0.2em;
  white-space: nowrap;
  /* Quieter than the words it follows; it only has to be found, not noticed. */
  opacity: 0.55;
}
</style>
