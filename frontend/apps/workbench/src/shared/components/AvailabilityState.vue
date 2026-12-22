<script setup lang="ts">
import type { AvailabilityStatus } from "../api/client";

defineProps<{
  status: AvailabilityStatus | string;
  reason?: string | null;
}>();

const LABELS: Record<string, string> = {
  OK: "可用",
  VALID_ZERO: "真实为零 (0)",
  MISSING_FIELD: "源字段缺失",
  INSUFFICIENT_SAMPLE: "样本量不足",
  NOT_APPLICABLE: "当前范围不适用",
  NOT_COMPUTED: "未计算",
};
</script>

<template>
  <span class="avail-pill" :data-status="status">
    <strong>{{ LABELS[status] ?? status }}</strong>
    <span v-if="reason" class="avail-pill__reason">· {{ reason }}</span>
  </span>
</template>

<style scoped>
.avail-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #334155;
}
.avail-pill[data-status="OK"] {
  background: #dcfce7;
  color: #166534;
}
.avail-pill[data-status="VALID_ZERO"] {
  background: #e0f2fe;
  color: #075985;
}
.avail-pill[data-status="MISSING_FIELD"] {
  background: #fef3c7;
  color: #92400e;
}
.avail-pill[data-status="INSUFFICIENT_SAMPLE"] {
  background: #ffedd5;
  color: #9a3412;
}
.avail-pill__reason {
  font-weight: 400;
  opacity: 0.9;
}
</style>
