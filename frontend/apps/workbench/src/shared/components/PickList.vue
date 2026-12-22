<script setup lang="ts" generic="T">
/** The list side of a list-and-detail page. */
defineProps<{ items: T[]; id: (item: T) => string; label: string }>();
const model = defineModel<string | null>({ required: true });
defineSlots<{ default(props: { item: T }): unknown }>();
</script>

<template>
  <ul class="picks" :aria-label="label">
    <li v-for="item in items" :key="id(item)">
      <button type="button" :aria-pressed="model === id(item)" @click="model = id(item)">
        <slot :item="item" />
      </button>
    </li>
  </ul>
</template>

<style scoped>
.picks {
  max-height: 78vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  border-top: 2px solid var(--ink);
  list-style: none;
}
button {
  display: grid;
  gap: 2px;
  width: 100%;
  padding: 11px 12px;
  border: 0;
  border-bottom: 1px solid var(--line);
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
button:hover {
  background: var(--fill);
}
button[aria-pressed="true"] {
  background: var(--accent-soft);
}
button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
@media (max-width: 960px) {
  .picks {
    max-height: 300px;
  }
}
</style>
