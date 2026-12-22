<script setup lang="ts">
import { useTabQuery } from "../../shared/composables/useTabQuery";
import EventReplay from "./EventReplay.vue";
import HighlightPicks from "./HighlightPicks.vue";
import SpreadLines from "./SpreadLines.vue";

const tab = useTabQuery(["events", "highlights", "spread"] as const);
</script>

<template>
  <div class="events">
    <el-tabs v-model="tab">
      <el-tab-pane name="events" label="热闹时刻" />
      <el-tab-pane name="highlights" label="名场面候选" />
      <el-tab-pane name="spread" label="梗的传播" />
    </el-tabs>
    <EventReplay v-if="tab === 'events'" />
    <HighlightPicks v-else-if="tab === 'highlights'" />
    <SpreadLines v-else />
  </div>
</template>

<style scoped>
.events {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 24px;
}
</style>
