<script setup lang="ts">
import { ref } from "vue";
import { useTabQuery } from "../../shared/composables/useTabQuery";
import LexiconPanel from "./LexiconPanel.vue";
import MemoryPanel from "./MemoryPanel.vue";
import TrendsPanel from "./TrendsPanel.vue";

const tab = useTabQuery(["trends", "memory", "lexicon"] as const);
const term = ref("");

function trace(word: string): void {
  term.value = word;
  tab.value = "memory";
}
</script>

<template>
  <div class="topics">
    <el-tabs v-model="tab">
      <el-tab-pane name="trends" label="热词和梗" />
      <el-tab-pane name="memory" label="查一个词的来历" />
      <el-tab-pane name="lexicon" label="群词库" />
    </el-tabs>
    <TrendsPanel v-if="tab === 'trends'" @trace="trace" />
    <MemoryPanel v-else-if="tab === 'memory'" v-model:term="term" />
    <LexiconPanel v-else />
  </div>
</template>

<style scoped>
.topics {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 28px;
}
</style>
