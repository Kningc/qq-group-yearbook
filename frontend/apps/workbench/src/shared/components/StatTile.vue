<script setup lang="ts">
/** One headline figure. Pass `open` as a label to make it lead to the original messages. */
defineProps<{
  label: string;
  value: string | number;
  note?: string | null;
  loading?: boolean;
  open?: string;
}>();
defineEmits<{ (e: "open"): void }>();
</script>

<template>
  <div class="stat">
    <span class="stat__label">{{ label }}</span>
    <el-skeleton v-if="loading" animated :rows="0" class="stat__skeleton">
      <template #template><el-skeleton-item variant="text" /></template>
    </el-skeleton>
    <template v-else>
      <strong class="stat__value">{{ value }}</strong>
      <span v-if="note" class="stat__note">{{ note }}</span>
      <el-link v-if="open" type="primary" class="stat__open" @click="$emit('open')">{{ open }}</el-link>
    </template>
  </div>
</template>

<style scoped>
.stat {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  min-width: 0;
  padding-left: 14px;
  border-left: 1px solid var(--line);
}
.stat__label {
  color: var(--ink-2);
  font-size: 13px;
}
.stat__value {
  font-size: 28px;
  font-weight: 650;
  line-height: 1.35;
  letter-spacing: -0.01em;
  overflow-wrap: anywhere;
}
.stat__note {
  color: var(--ink-3);
  font-size: 13px;
}
.stat__open {
  font-size: 13px;
}
.stat__skeleton {
  width: 96px;
  margin: 10px 0;
}
</style>
