<script setup lang="ts">
import { computed } from "vue";
import type { DecompositionDto, GroupContributionDto } from "../../shared/api/client";
import { NEUTRAL, SERIES } from "../../shared/charts/theme";
import { formatNumber, formatSigned } from "../../shared/labels";

const props = defineProps<{
  data: DecompositionDto;
  labelA: string;
  labelB: string;
  selected: GroupContributionDto["group"];
}>();
const emit = defineEmits<{ (e: "select", group: GroupContributionDto["group"]): void }>();

const NAMES = { continuing: "持续发言", lost: "不再发言", new: "新增发言" } as const;
const WIDTH = 640;
const HEIGHT = 250;
const TOP = 26;
const BOTTOM = 210;
const BAR = 56;

interface Bar {
  key: string;
  name: string;
  from: number;
  to: number;
  label: string;
  color: string;
  group?: GroupContributionDto["group"];
}

const bars = computed<Bar[]>(() => {
  const d = props.data;
  const out: Bar[] = [
    { key: "a", name: props.labelA, from: 0, to: d.value_a, label: formatNumber(d.value_a), color: NEUTRAL },
  ];
  let running = d.value_a;
  for (const g of d.groups) {
    out.push({
      key: g.group,
      group: g.group,
      name: `${NAMES[g.group]} ${g.member_count} 人`,
      from: running,
      to: running + g.contribution,
      label: formatSigned(g.contribution),
      color: g.contribution < 0 ? SERIES[1] : SERIES[0],
    });
    running += g.contribution;
  }
  out.push({
    key: "b", name: props.labelB, from: 0, to: d.value_b, label: formatNumber(d.value_b), color: NEUTRAL,
  });
  return out;
});

// The scale always includes zero; per-capita steps may legitimately dip below it.
const scale = computed(() => {
  const values = bars.value.flatMap((b) => [b.from, b.to]);
  const max = Math.max(0, ...values);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  return (v: number) => BOTTOM - ((v - min) / span) * (BOTTOM - TOP);
});
const step = computed(() => WIDTH / bars.value.length);

function shape(b: Bar, index: number) {
  const y1 = scale.value(b.from);
  const y2 = scale.value(b.to);
  return {
    x: index * step.value + (step.value - BAR) / 2,
    y: Math.min(y1, y2),
    height: Math.max(2, Math.abs(y1 - y2)),
    cx: index * step.value + step.value / 2,
    end: y2,
  };
}
function pick(b: Bar): void {
  if (b.group) emit("select", b.group);
}
</script>

<template>
  <svg
    class="waterfall"
    data-testid="waterfall"
    :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
    role="group"
    :aria-label="`从${labelA}到${labelB}的变化分解`"
  >
    <line :x1="0" :x2="WIDTH" :y1="scale(0)" :y2="scale(0)" :stroke="NEUTRAL" />
    <g
      v-for="(b, i) in bars"
      :key="b.key"
      :class="{ pickable: b.group, picked: b.group === selected }"
      :role="b.group ? 'button' : undefined"
      :tabindex="b.group ? 0 : undefined"
      :aria-pressed="b.group ? b.group === selected : undefined"
      :aria-label="`${b.name}：${b.label}`"
      :data-bar="b.key"
      @click="pick(b)"
      @keydown.enter="pick(b)"
      @keydown.space.prevent="pick(b)"
    >
      <title>{{ b.name }}：{{ b.label }}</title>
      <rect class="hit" :x="i * step" y="0" :width="step" :height="HEIGHT" rx="8" />
      <line
        v-if="i < bars.length - 1"
        :x1="shape(b, i).x + BAR"
        :x2="shape(bars[i + 1], i + 1).x"
        :y1="shape(b, i).end"
        :y2="shape(b, i).end"
        :stroke="NEUTRAL"
        stroke-dasharray="3 3"
      />
      <rect
        :x="shape(b, i).x"
        :y="shape(b, i).y"
        :width="BAR"
        :height="shape(b, i).height"
        :fill="b.color"
        rx="3"
      />
      <text :x="shape(b, i).cx" :y="shape(b, i).y - 7" class="value">{{ b.label }}</text>
      <text :x="shape(b, i).cx" :y="HEIGHT - 14" class="name">{{ b.name }}</text>
    </g>
  </svg>
</template>

<style scoped>
.waterfall {
  display: block;
  width: 100%;
  max-width: 760px;
}
.hit {
  fill: transparent;
}
.pickable {
  cursor: pointer;
  outline: none;
}
.pickable:hover .hit,
.pickable:focus-visible .hit {
  fill: var(--fill);
}
.picked .hit {
  fill: var(--accent-soft);
}
.value,
.name {
  text-anchor: middle;
  font-size: 13px;
  fill: var(--ink);
}
.name {
  font-size: 12px;
  fill: var(--ink-2);
}
</style>
