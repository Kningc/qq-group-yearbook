<script setup lang="ts">
import { computed, ref } from "vue";
import type { SceneSeriesPoint } from "../contracts/scene";
import { crossesYears, dayText, hourText } from "../text";

const props = defineProps<{ points: SceneSeriesPoint[]; caption: string }>();

const max = computed(() => Math.max(1, ...props.points.map((p) => p.value)));
const withYear = computed(() => crossesYears(props.points[0]?.label, props.points.at(-1)?.label));
const isHours = computed(() => /^\d{2}时$/.test(props.points[0]?.label ?? ""));
const active = ref<number | null>(null);

const name = (label: string) =>
  isHours.value ? hourText(Number.parseInt(label, 10)) : dayText(label, withYear.value);
const tick = (label: string) =>
  isHours.value ? String(Number.parseInt(label, 10)) : dayText(label).replace(" 月", "月");
/** 24 hour labels do not fit on a phone; every sixth one is enough to read the axis. */
const showTick = (i: number) => !isHours.value || i % 6 === 0 || i === props.points.length - 1;

const peak = computed(() =>
  props.points.reduce((best, p, i) => (p.value > props.points[best].value ? i : best), 0),
);
const readout = computed(() => {
  const p = props.points[active.value ?? peak.value];
  const text = `${name(p.label)} ${p.value.toLocaleString()} 条`;
  return active.value === null ? `最多：${text}` : text;
});
</script>

<template>
  <figure class="chart">
    <figcaption>
      <h3>{{ caption }}</h3>
      <span>{{ readout }}</span>
    </figcaption>
    <div class="bars" role="img" :aria-label="`${caption}，${readout}`" @pointerleave="active = null">
      <div
        v-for="(p, i) in points"
        :key="p.label"
        class="col"
        :class="{ 'col--on': i === (active ?? peak) }"
        @pointerenter="active = i"
        @click="active = i"
      >
        <span class="track"><i :style="{ height: `${(p.value / max) * 100}%` }" /></span>
        <small>{{ showTick(i) ? tick(p.label) : "" }}</small>
      </div>
    </div>
  </figure>
</template>

<style scoped>
.bars {
  display: flex;
  height: 132px;
}
.col {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
}
/* Holds the bar apart from its label, which would otherwise squash the tallest bars. */
.track {
  flex: 1;
  min-height: 0;
  width: 100%;
  padding: 0 1px;
  display: flex;
  align-items: flex-end;
  border-bottom: 1px solid var(--border);
}
.track i {
  width: 100%;
  max-width: 28px;
  margin: 0 auto;
  border-radius: 4px 4px 0 0;
  background: var(--accent);
  opacity: 0.55;
}
.col--on .track i {
  opacity: 1;
}
.col small {
  height: 20px;
  padding-top: 4px;
  color: var(--muted);
  font-size: 12px;
  line-height: 16px;
  white-space: nowrap;
}
</style>
