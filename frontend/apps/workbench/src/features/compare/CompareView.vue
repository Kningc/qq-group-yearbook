<script setup lang="ts">
import { useTabQuery } from "../../shared/composables/useTabQuery";
import DatasetCompare from "./DatasetCompare.vue";
import ObservationHistory from "./ObservationHistory.vue";
import PeriodCompare from "./PeriodCompare.vue";

const tab = useTabQuery(["periods", "datasets", "observations"] as const);
</script>

<template>
  <div class="compare">
    <el-tabs v-model="tab">
      <el-tab-pane name="periods" label="两个时段" />
      <el-tab-pane name="datasets" label="两个群" />
      <el-tab-pane name="observations" label="名片与头衔的变化" />
    </el-tabs>
    <PeriodCompare v-if="tab === 'periods'" />
    <DatasetCompare v-else-if="tab === 'datasets'" />
    <ObservationHistory v-else />
  </div>
</template>

<style scoped>
.compare {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 28px;
}
</style>
