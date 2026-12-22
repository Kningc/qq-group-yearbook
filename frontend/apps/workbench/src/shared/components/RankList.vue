<script setup lang="ts" generic="T">
/** Ranking whose bars show the distance between places, not just their order. */
import { computed } from "vue";

const props = defineProps<{
  items: T[];
  value: (item: T) => number;
  id: (item: T) => string;
  /** Text at the end of the row; defaults to the plain number. */
  text?: (item: T) => string;
  rank?: (item: T) => number;
  /** Makes every row a button with this accessible description. */
  action?: (item: T) => string;
}>();
defineEmits<{ (e: "open", item: T): void }>();
defineSlots<{ default(props: { item: T }): unknown }>();

const max = computed(() => Math.max(1, ...props.items.map(props.value)));
</script>

<template>
  <ol class="ranks">
    <li v-for="(item, i) in items" :key="id(item)">
      <component
        :is="action ? 'button' : 'div'"
        :type="action ? 'button' : undefined"
        :title="action?.(item)"
        class="rank"
        @click="action && $emit('open', item)"
      >
        <span class="rank__no">{{ rank?.(item) ?? i + 1 }}</span>
        <span class="rank__label"><slot :item="item" /></span>
        <span class="rank__track" aria-hidden="true">
          <span class="rank__bar" :style="{ width: `${(value(item) / max) * 100}%` }" />
        </span>
        <span class="rank__value">{{ text?.(item) ?? value(item).toLocaleString() }}</span>
      </component>
    </li>
  </ol>
</template>

<style scoped>
/* All rows share one set of columns, so a long name cannot push its own bar out of line. */
.ranks {
  display: grid;
  grid-template-columns: auto minmax(0, 1.3fr) minmax(40px, 1fr) fit-content(45%);
  column-gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.ranks li,
.rank {
  display: grid;
  grid-column: 1 / -1;
  grid-template-columns: subgrid;
}
.rank {
  align-items: center;
  width: 100%;
  min-height: 38px;
  padding: 6px 8px 6px 0;
  border: 0;
  border-bottom: 1px solid var(--line);
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
}
button.rank {
  cursor: pointer;
}
button.rank:hover {
  background: var(--fill);
}
button.rank:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.rank__no {
  min-width: 24px;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.rank__label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.rank__track {
  height: 8px;
}
.rank__bar {
  display: block;
  height: 100%;
  min-width: 2px;
  border-radius: 0 4px 4px 0;
  background: var(--bar);
}
.rank__value {
  min-width: 56px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  text-align: right;
  overflow-wrap: anywhere;
}
</style>
