<script setup lang="ts">
/** Says why a figure is missing. A figure that is simply there needs no badge. */
import type { AvailabilityStatus } from "../api/client";

defineProps<{ status: AvailabilityStatus | string; reason?: string | null }>();

const LABELS: Record<string, string> = {
  OK: "可用",
  VALID_ZERO: "确实为 0",
  MISSING_FIELD: "导出文件缺少这项数据",
  INSUFFICIENT_SAMPLE: "数据太少，暂不下结论",
  NOT_APPLICABLE: "当前范围不适用",
  NOT_COMPUTED: "还没有计算",
};
</script>

<template>
  <p v-if="status !== 'OK'" class="availability" :data-status="status">
    <strong>{{ LABELS[status] ?? status }}</strong><template v-if="reason">：{{ reason }}</template>
  </p>
</template>

<style scoped>
.availability {
  margin: 0;
  color: var(--ink-3);
  font-size: 13px;
}
.availability strong {
  color: var(--ink-2);
  font-weight: 600;
}
</style>
