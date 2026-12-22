<script setup lang="ts">
import { ref } from "vue";
import DatasetCompare from "./DatasetCompare.vue";
import ObservationHistory from "./ObservationHistory.vue";
import PeriodCompare from "./PeriodCompare.vue";

const TABS = [
  { id: "periods", name: "两时段对比" },
  { id: "observations", name: "名片与头衔观测" },
  { id: "datasets", name: "跨群汇总对比" },
] as const;
const tab = ref<(typeof TABS)[number]["id"]>("periods");
</script>

<template>
  <div class="stack">
    <div class="controls" role="tablist" aria-label="对比类型">
      <button
        v-for="t in TABS"
        :key="t.id"
        type="button"
        role="tab"
        :aria-selected="tab === t.id"
        :class="{ 'btn-primary': tab === t.id }"
        @click="tab = t.id"
      >
        {{ t.name }}
      </button>
    </div>
    <PeriodCompare v-if="tab === 'periods'" />
    <ObservationHistory v-else-if="tab === 'observations'" />
    <DatasetCompare v-else />
  </div>
</template>

<style scoped src="./compare.css"></style>
