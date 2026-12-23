<script setup lang="ts">
import { computed } from "vue";
import type { SceneRankingItem } from "../contracts/scene";
import AiMark from "./AiMark.vue";

const props = defineProps<{ items: SceneRankingItem[]; unit: string }>();
const max = computed(() => Math.max(1, ...props.items.map((i) => i.value)));
</script>

<template>
  <ol class="ranks">
    <li v-for="(item, idx) in items" :key="`${item.label}-${idx}`">
      <span class="rank" aria-hidden="true">{{ item.rank }}</span>
      <span class="who">
        <strong>{{ item.label }}</strong>
        <small v-if="item.extra">{{ item.extra }}</small>
        <span v-if="item.note" class="about">{{ item.note }}<AiMark /></span>
      </span>
      <span class="count">{{ item.value.toLocaleString() }}<small v-if="unit">{{ unit }}</small></span>
      <span class="bar" aria-hidden="true"><i :style="{ width: `${(item.value / max) * 100}%` }" /></span>
    </li>
  </ol>
</template>

<style scoped>
.ranks {
  display: grid;
  gap: 14px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.ranks li {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto;
  column-gap: 8px;
  align-items: baseline;
  break-inside: avoid;
}
.rank {
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.ranks li:nth-child(-n + 3) .rank {
  color: var(--accent-secondary);
  font-weight: 700;
}
.who {
  overflow-wrap: anywhere;
}
.who strong {
  margin-right: 8px;
  font-weight: 600;
}
.who small {
  display: inline-block;
}
.about {
  display: block;
  font-size: 15px;
}
.count small {
  margin-left: 3px;
}
.who small,
.count small {
  color: var(--muted);
  font-size: 13px;
}
.count {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.bar {
  grid-column: 2 / -1;
  height: 4px;
  margin-top: 5px;
}
.bar i {
  display: block;
  height: 100%;
  min-width: 4px;
  border-radius: 0 4px 4px 0;
  background: var(--accent);
}
</style>
