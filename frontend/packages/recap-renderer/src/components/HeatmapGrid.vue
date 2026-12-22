<script setup lang="ts">
import { computed, ref } from "vue";
import { hourText } from "../text";

const props = defineProps<{ matrix: number[][] }>();

const WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const max = computed(() => Math.max(1, ...props.matrix.flat()));
const active = ref<[number, number] | null>(null);
const peak = computed<[number, number]>(() => {
  let best: [number, number] = [0, 0];
  props.matrix.forEach((row, d) =>
    row.forEach((v, h) => {
      if (v > props.matrix[best[0]][best[1]]) best = [d, h];
    }),
  );
  return best;
});
const readout = computed(() => {
  const [d, h] = active.value ?? peak.value;
  const text = `${WEEKDAYS[d]}${hourText(h)} ${(props.matrix[d]?.[h] ?? 0).toLocaleString()} 条`;
  return active.value === null ? `最多：${text}` : text;
});

/** One hue from faint to full; empty hours keep a trace so the grid stays readable. */
const shade = (v: number) => (v <= 0 ? 0.07 : 0.18 + (v / max.value) * 0.82);
</script>

<template>
  <figure class="chart">
    <figcaption>
      <h3>一周里的每个小时</h3>
      <span>{{ readout }}</span>
    </figcaption>
    <div class="grid" role="img" :aria-label="`一周里每个小时的消息数，${readout}`" @pointerleave="active = null">
      <div v-for="(row, d) in matrix" :key="d" class="row">
        <span class="day">{{ WEEKDAYS[d] }}</span>
        <i
          v-for="(v, h) in row"
          :key="h"
          :style="{ opacity: shade(v) }"
          @pointerenter="active = [d, h]"
          @click="active = [d, h]"
        />
      </div>
      <div class="row hours">
        <span />
        <small v-for="h in 24" :key="h">{{ (h - 1) % 6 === 0 || h === 24 ? h - 1 : "" }}</small>
      </div>
    </div>
    <p class="key" aria-hidden="true">
      少<i v-for="s in [0, 0.25, 0.5, 0.75, 1]" :key="s" :style="{ opacity: shade(s * max) }" />多
    </p>
  </figure>
</template>

<style scoped>
.grid {
  display: grid;
  gap: 2px;
}
.row {
  display: grid;
  grid-template-columns: 36px repeat(24, minmax(0, 1fr));
  gap: 2px;
  align-items: center;
}
.row i,
.key i {
  border-radius: 3px;
  background: var(--accent);
}
.row i {
  height: 17px;
}
.day,
.hours small,
.key {
  color: var(--muted);
  font-size: 12px;
}
.hours small {
  height: 20px;
  padding-top: 4px;
  line-height: 16px;
  text-align: center;
}
.key {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 3px;
  margin: 2px 0 0;
}
.key i {
  width: 14px;
  height: 14px;
}
.key i:first-of-type {
  margin-left: 4px;
}
.key i:last-of-type {
  margin-right: 4px;
}
</style>
