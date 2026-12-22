<script setup lang="ts">
import { computed } from "vue";
import type { SceneRankingItem } from "../contracts/scene";

const props = defineProps<{ items: SceneRankingItem[]; unit: string }>();
const max = computed(() => Math.max(1, ...props.items.map((i) => i.value)));
/** Area follows the count, so a word twice as common does not look four times as big. */
const size = (value: number) => `${(15 + 17 * Math.sqrt(value / max.value)).toFixed(1)}px`;
</script>

<template>
  <ol class="words">
    <li v-for="(item, idx) in items" :key="`${item.label}-${idx}`" :title="item.extra">
      <span :style="{ fontSize: size(item.value) }">{{ item.label }}</span>
      <small>{{ item.value.toLocaleString() }}<span class="sr"> {{ unit }}</span></small>
    </li>
  </ol>
</template>

<style scoped>
.words {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 20px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.words li {
  max-width: 100%;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.words li > span {
  font-family: var(--font-heading);
  font-weight: 600;
}
.words li:nth-child(-n + 3) > span {
  color: var(--accent);
}
.words small {
  margin-left: 4px;
  color: var(--muted);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.sr {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
