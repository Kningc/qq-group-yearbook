<script setup lang="ts">
import { computed } from "vue";
import type { SceneSeriesPoint } from "../contracts/scene";

const props = defineProps<{
  points: SceneSeriesPoint[];
  caption?: string;
}>();

const width = 680;
const height = 116;
const padX = 8;
const padY = 12;

const maxVal = computed(() => {
  const m = props.points.reduce((acc, p) => Math.max(acc, p.value), 0);
  return m > 0 ? m : 1;
});

const coords = computed(() => {
  const n = props.points.length;
  if (n === 0) return [];
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;
  return props.points.map((pt, idx) => {
    const x = n === 1 ? width / 2 : padX + (idx / (n - 1)) * innerW;
    const y = padY + innerH - (pt.value / maxVal.value) * innerH;
    return { x: Number(x.toFixed(1)), y: Number(y.toFixed(1)), pt };
  });
});

const linePath = computed(() => {
  if (!coords.value.length) return "";
  return coords.value.map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x},${c.y}`).join(" ");
});

const areaPath = computed(() => {
  if (!coords.value.length) return "";
  const base = height - padY;
  const first = coords.value[0];
  const last = coords.value[coords.value.length - 1];
  return `${linePath.value} L${last.x},${base} L${first.x},${base} Z`;
});
</script>

<template>
  <div v-if="points.length" class="spark-wrap">
    <div class="spark-meta">
      <span>{{ caption || "趋势曲线" }}</span>
      <span>峰值 {{ maxVal.toLocaleString() }} 条</span>
    </div>
    <svg
      class="spark-svg"
      :viewBox="`0 0 ${width} ${height}`"
      preserveAspectRatio="none"
      role="img"
      :aria-label="caption || '趋势曲线'"
    >
      <path :d="areaPath" class="spark-area" />
      <path :d="linePath" class="spark-line" />
    </svg>
    <div class="spark-axis">
      <span>{{ points[0]?.label }}</span>
      <span>{{ points[Math.floor(points.length / 2)]?.label }}</span>
      <span>{{ points[points.length - 1]?.label }}</span>
    </div>
  </div>
</template>

<style scoped>
.spark-wrap {
  padding: 12px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
}
.spark-meta,
.spark-axis {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.spark-svg {
  width: 100%;
  height: 92px;
  display: block;
  margin: 6px 0 4px;
}
.spark-area {
  fill: var(--accent);
  opacity: 0.16;
}
.spark-line {
  fill: none;
  stroke: var(--accent);
  stroke-width: 2.2;
  stroke-linejoin: round;
  stroke-linecap: round;
}
</style>
