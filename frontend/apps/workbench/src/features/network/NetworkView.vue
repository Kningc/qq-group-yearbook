<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useTabQuery } from "../../shared/composables/useTabQuery";
import { useWorkbenchStore } from "../../stores/workbench";
import NetworkMap from "./NetworkMap.vue";
import PairProfile from "./PairProfile.vue";
import RelationHistory from "./RelationHistory.vue";

const store = useWorkbenchStore();
const tab = useTabQuery(["map", "history", "pair"] as const);
const pair = ref<[string, string] | null>(null);
const people = computed(() => Object.keys(store.memberMap));

function openPair(a: string, b: string): void {
  pair.value = [a, b];
  tab.value = "pair";
}
// A pair belongs to one group; never carry it into another dataset.
watch(
  () => store.activeDatasetId,
  () => (pair.value = null),
);
</script>

<template>
  <div class="stack">
    <el-tabs v-model="tab">
      <el-tab-pane name="map" label="关系图" />
      <el-tab-pane name="history" label="随时间变化" />
      <el-tab-pane name="pair" label="两个人之间" />
    </el-tabs>
    <NetworkMap v-if="tab === 'map'" @pair="openPair" />
    <RelationHistory v-else-if="tab === 'history'" @pair="openPair" />
    <PairProfile v-else v-model:pair="pair" :people="people" />
  </div>
</template>

<style scoped>
.stack {
  gap: 28px;
}
</style>
