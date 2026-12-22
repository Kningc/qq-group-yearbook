<script setup lang="ts">
import type { ImportRecordDto } from "../api/client";
import { CONFIDENCE_LABELS, EXPORT_SOURCE_LABELS } from "../labels";
import { formatTs } from "../time";

defineProps<{
  record: Pick<
    ImportRecordDto,
    "export_time_ms" | "export_time_source" | "export_time_confidence"
  >;
  timezone: string;
}>();
</script>

<template>
  <span class="time-badge">
    <span class="time-badge__time">{{ formatTs(record.export_time_ms, timezone) }}</span>
    <span class="time-badge__pill" :data-confidence="record.export_time_confidence">
      {{ CONFIDENCE_LABELS[record.export_time_confidence] }}
    </span>
    <span>{{ EXPORT_SOURCE_LABELS[record.export_time_source] }}</span>
  </span>
</template>

<style scoped>
.time-badge {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #475569;
}
.time-badge__time {
  font-variant-numeric: tabular-nums;
}
.time-badge__pill {
  padding: 1px 8px;
  border-radius: 999px;
  background: #e2e8f0;
  color: #334155;
  white-space: nowrap;
}
.time-badge__pill[data-confidence="high"] {
  background: #dcfce7;
  color: #166534;
}
.time-badge__pill[data-confidence="inferred"] {
  background: #e0f2fe;
  color: #075985;
}
.time-badge__pill[data-confidence="low"] {
  background: #ffedd5;
  color: #9a3412;
}
</style>
