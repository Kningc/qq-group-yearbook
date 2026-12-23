<script setup lang="ts">
/** Says in words that a row opens; the button around it carries `aria-expanded`. */
import { ArrowDown } from "@element-plus/icons-vue";

defineProps<{ open: boolean }>();
</script>

<template>
  <span class="hint" :class="{ 'hint--open': open }" aria-hidden="true">
    {{ open ? "收起" : "展开" }}<el-icon><ArrowDown /></el-icon>
  </span>
</template>

<style scoped>
.hint {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 3px;
  color: var(--accent);
  font-size: 13px;
  font-weight: 400;
}
.hint .el-icon {
  transition: transform 0.15s;
}
.hint--open .el-icon {
  transform: rotate(180deg);
}
</style>
