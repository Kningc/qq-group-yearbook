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

const TONES: Record<string, "success" | "primary" | "warning" | "info"> = {
  high: "success",
  inferred: "primary",
  low: "warning",
};
</script>

<template>
  <span class="time-badge" :data-confidence="record.export_time_confidence">
    <span class="figure">{{ formatTs(record.export_time_ms, timezone) }}</span>
    <el-tag :type="TONES[record.export_time_confidence] ?? 'info'" size="small" disable-transitions>
      {{ CONFIDENCE_LABELS[record.export_time_confidence] }}
    </el-tag>
    <span>{{ EXPORT_SOURCE_LABELS[record.export_time_source] }}</span>
  </span>
</template>

<style scoped>
.time-badge {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  color: var(--ink-3);
  font-size: 13px;
  font-weight: 400;
}
</style>
