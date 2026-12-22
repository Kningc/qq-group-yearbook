<script setup lang="ts">
/** One titled part of a page, opened by an ink rule like a table in a printed yearbook. */
defineProps<{ title: string; note?: string | null }>();
</script>

<template>
  <section class="page-section">
    <header class="page-section__head">
      <div class="page-section__text">
        <h2>{{ title }}</h2>
        <p v-if="note || $slots.note" class="note"><slot name="note">{{ note }}</slot></p>
      </div>
      <div v-if="$slots.actions" class="cluster"><slot name="actions" /></div>
    </header>
    <slot />
  </section>
</template>

<style scoped>
.page-section {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  min-width: 0;
  padding-top: 14px;
  border-top: 2px solid var(--ink);
}
.page-section__head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px 20px;
}
.page-section__text {
  display: grid;
  gap: 4px;
  min-width: 0;
}
h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 650;
  line-height: 1.4;
}
</style>
