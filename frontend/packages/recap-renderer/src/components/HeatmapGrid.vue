<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  matrix: number[][];
}>();

const WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

const maxVal = computed(() => {
  let m = 0;
  for (const row of props.matrix) {
    for (const v of row) {
      if (v > m) m = v;
    }
  }
  return m > 0 ? m : 1;
});

function cellOpacity(v: number): number {
  if (v <= 0) return 0.08;
  return 0.18 + (v / maxVal.value) * 0.82;
}
</script>

<template>
  <div class="hm-wrap" role="img" aria-label="24x7 发言热力图">
    <div class="hm-head">
      <span class="hm-day-spacer" />
      <span v-for="h in 24" :key="h" class="hm-hour-lbl">
        {{ (h - 1) % 3 === 0 ? String(h - 1).padStart(2, "0") : "" }}
      </span>
    </div>
    <div v-for="(row, rIdx) in matrix" :key="rIdx" class="hm-row">
      <span class="hm-day-lbl">{{ WEEKDAYS[rIdx] ?? `D${rIdx + 1}` }}</span>
      <span
        v-for="(val, cIdx) in row"
        :key="cIdx"
        class="hm-cell"
        :style="{ opacity: cellOpacity(val) }"
        :title="`${WEEKDAYS[rIdx] ?? ''} ${String(cIdx).padStart(2, '0')}:00 · ${val} 条`"
      />
    </div>
  </div>
</template>

<style scoped>
.hm-wrap {
  display: grid;
  gap: 4px;
  padding: 12px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
}
.hm-head,
.hm-row {
  display: grid;
  grid-template-columns: 34px repeat(24, minmax(0, 1fr));
  gap: 3px;
  align-items: center;
}
.hm-hour-lbl {
  font-size: 9px;
  text-align: center;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.hm-day-lbl {
  font-size: 10px;
  color: var(--muted);
}
.hm-cell {
  display: block;
  height: 14px;
  border-radius: 3px;
  background: var(--accent);
}
</style>
