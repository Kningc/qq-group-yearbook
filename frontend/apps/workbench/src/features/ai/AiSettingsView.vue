<script setup lang="ts">
import { useTabQuery } from "../../shared/composables/useTabQuery";
import AiSettingsPanel from "./AiSettingsPanel.vue";
import AiUsagePanel from "./AiUsagePanel.vue";

const tab = useTabQuery(["settings", "usage"] as const);
</script>

<template>
  <div class="ai">
    <el-tabs v-model="tab">
      <el-tab-pane name="settings" label="模型与文风" />
      <el-tab-pane name="usage" label="授权与用量" />
    </el-tabs>
    <AiSettingsPanel v-if="tab === 'settings'" />
    <AiUsagePanel v-else />
  </div>
</template>

<style scoped>
.ai {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 28px;
}
</style>
