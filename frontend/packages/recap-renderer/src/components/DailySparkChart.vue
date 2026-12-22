<script setup lang="ts">
import { computed, ref } from "vue";
import type { SceneSeriesPoint } from "../contracts/scene";
import { crossesYears, dayText } from "../text";

const props = withDefaults(
  defineProps<{ points: SceneSeriesPoint[]; caption?: string; weekly?: boolean }>(),
  { caption: "每天的消息数", weekly: false },
);

const W = 680;
const H = 110;
const max = computed(() => Math.max(1, ...props.points.map((p) => p.value)));
const withYear = computed(() => crossesYears(props.points[0]?.label, props.points.at(-1)?.label));
const active = ref<number | null>(null);

const xOf = (i: number) => (props.points.length < 2 ? W / 2 : (i / (props.points.length - 1)) * W);
const yOf = (v: number) => H - (v / max.value) * (H - 4);
const line = computed(() =>
  props.points.map((p, i) => `${i ? "L" : "M"}${xOf(i).toFixed(1)},${yOf(p.value).toFixed(1)}`).join(" "),
);
const area = computed(() => `${line.value} L${xOf(props.points.length - 1)},${H} L${xOf(0)},${H} Z`);

const peak = computed(() =>
  props.points.reduce((best, p, i) => (p.value > props.points[best].value ? i : best), 0),
);
const nameOf = (i: number) =>
  dayText(props.points[i].label, withYear.value) + (props.weekly ? "起的一周" : "");
const readout = computed(() => {
  const i = active.value ?? peak.value;
  const text = `${nameOf(i)} ${props.points[i].value.toLocaleString()} 条`;
  return active.value === null ? `最多：${text}` : text;
});

function track(e: PointerEvent): void {
  const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
  const ratio = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
  active.value = Math.round(ratio * (props.points.length - 1));
}
</script>

<template>
  <figure v-if="points.length" class="chart">
    <figcaption>
      <h3>{{ caption }}</h3>
      <span>{{ readout }}</span>
    </figcaption>
    <div class="plot" @pointermove="track" @pointerdown="track" @pointerleave="active = null">
      <svg
        :viewBox="`0 0 ${W} ${H}`"
        preserveAspectRatio="none"
        role="img"
        :aria-label="`${caption}，${readout}`"
      >
        <path :d="area" class="area" />
        <path :d="line" class="line" vector-effect="non-scaling-stroke" />
      </svg>
      <span v-if="active !== null" class="cursor" :style="{ left: `${(xOf(active) / W) * 100}%` }" />
    </div>
    <div class="axis" aria-hidden="true">
      <span>{{ dayText(points[0].label, withYear) }}</span>
      <span v-if="points.length > 1">{{ dayText(points[points.length - 1].label, withYear) }}</span>
    </div>
  </figure>
</template>

<style scoped>
.plot {
  position: relative;
  border-bottom: 1px solid var(--border);
}
.plot svg {
  display: block;
  width: 100%;
  height: 110px;
}
.area {
  fill: var(--accent);
  opacity: 0.14;
}
.line {
  fill: none;
  stroke: var(--accent);
  stroke-width: 2px;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.cursor {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 1px;
  background: var(--muted);
  pointer-events: none;
}
.axis {
  display: flex;
  justify-content: space-between;
  padding-top: 4px;
  color: var(--muted);
  font-size: 12px;
}
</style>
