<script setup lang="ts">
import { computed } from "vue";
import type { ComparabilityCheckDto } from "../../shared/api/client";
import PageSection from "../../shared/components/PageSection.vue";

const props = defineProps<{
  checks: ComparabilityCheckDto[];
  labelA: string;
  labelB: string;
}>();

type Level = ComparabilityCheckDto["level"];
const LEVELS: Record<Level, string> = { ok: "可比", info: "留意", warn: "注意", block: "不可比" };
const TONES: Record<Level, "success" | "primary" | "warning" | "danger"> = {
  ok: "success",
  info: "primary",
  warn: "warning",
  block: "danger",
};
const notices = computed(() => props.checks.filter((c) => c.level === "warn" || c.level === "block"));
</script>

<template>
  <PageSection title="能不能直接比" data-testid="comparability">
    <ul v-if="notices.length" class="plain-list notices">
      <li v-for="(c, i) in notices" :key="i" class="notice">
        <el-tag :type="TONES[c.level]" disable-transitions>{{ LEVELS[c.level] }}</el-tag>
        <span><strong>{{ c.label }}</strong>：{{ c.message }}（{{ c.value_a }} / {{ c.value_b }}）</span>
      </li>
    </ul>
    <p v-else class="note">两边没有影响比较的明显差异。</p>
    <el-collapse>
      <el-collapse-item :title="`查看全部 ${checks.length} 项核对`">
        <el-table :data="checks">
          <el-table-column prop="label" label="项目" min-width="120" />
          <el-table-column label="结论" width="92">
            <template #default="{ row }">
              <el-tag :type="TONES[row.level as Level]" disable-transitions>{{ LEVELS[row.level as Level] }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="value_a" :label="labelA" min-width="110" />
          <el-table-column prop="value_b" :label="labelB" min-width="110" />
          <el-table-column prop="message" label="说明" min-width="220" />
        </el-table>
      </el-collapse-item>
    </el-collapse>
  </PageSection>
</template>

<style scoped>
.notices {
  gap: 8px;
}
.notice {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
</style>
