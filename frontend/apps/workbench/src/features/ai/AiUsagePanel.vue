<script setup lang="ts">
/** The permission for the current group, what was sent under it, and a way to forget it all. */
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, ref, watch } from "vue";
import AiRequestDialog from "../../shared/ai/AiRequestDialog.vue";
import { batchError, KIND_NAMES, STATUS_NAMES } from "../../shared/ai/labels";
import { refreshAiWords } from "../../shared/ai/refresh";
import { api, type AiJobResponse, type AiUsageDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText, formatNumber } from "../../shared/labels";
import { formatMinute } from "../../shared/time";
import { useAiStore } from "../../stores/ai";
import { useWorkbenchStore } from "../../stores/workbench";

const ai = useAiStore();
const store = useWorkbenchStore();
const usage = ref<AiUsageDto[] | null>(null);
const details = ref<Record<string, AiJobResponse>>({});
const looking = ref<{ job: string; batch: string } | null>(null);
const error = ref<string | null>(null);

const total = computed(() => (usage.value ?? []).reduce((sum, u) => sum + u.spent_tokens, 0));
const endpoints = computed(() =>
  (ai.grant?.endpoints ?? []).map((e) => ({ ...e, name: e.slot === "vlm" ? "图片" : "聊天片段" })),
);

async function load(): Promise<void> {
  const group = store.activeGroupId;
  usage.value = null;
  details.value = {};
  if (!group) return;
  try {
    await ai.loadConfig();
    const rows = await api.listAiUsage(group);
    if (group === store.activeGroupId) usage.value = rows;
  } catch (err) {
    error.value = errorText(err);
  }
}
async function expand(row: AiUsageDto): Promise<void> {
  if (!row.current || details.value[row.job_id]) return;
  try {
    details.value = { ...details.value, [row.job_id]: await api.getAiJob(row.job_id) };
  } catch (err) {
    error.value = errorText(err);
  }
}
async function withdraw(): Promise<void> {
  const group = store.activeGroupId;
  if (!group) return;
  ai.grant = await api.withdrawAiGrant(group);
  ElMessage.success("已收回授权，不会再发送这个群的内容");
}
async function clear(): Promise<void> {
  const group = store.activeGroupId;
  if (!group) return;
  const sure = await ElMessageBox.confirm(
    "这个群里 AI 写的标题、经过、小传、解释和图片说明都会删除，包括你改过的，不能恢复。已冻结的报告不受影响。",
    "清空 AI 写的内容",
    { confirmButtonText: "清空", cancelButtonText: "取消", type: "warning" },
  ).catch(() => null);
  if (!sure) return;
  try {
    const { removed } = await api.clearAiNotes(group);
    refreshAiWords();
    ElMessage.success(`已清空 ${removed} 条`);
  } catch (err) {
    ElMessage.error(errorText(err));
  }
}
watch(() => store.activeGroupId, load, { immediate: true });
watch(() => ai.running.length, (now, before) => now < before && void load());
</script>

<template>
  <el-empty v-if="!store.activeGroupId" description="还没有导入任何群" />
  <div v-else class="page-stack">
    <ErrorNotice :message="error" />
    <PageSection title="授权" note="每个群单独授权。没有授权时，这个群的内容不会发送。">
      <template v-if="ai.grant?.granted">
        <p v-if="ai.grant.problem">{{ ai.grant.problem }}。下次点生成时会再问你。</p>
        <ul class="plain-list">
          <li v-for="e in endpoints" :key="e.slot">可以把{{ e.name }}发给 {{ e.model }}（{{ e.base_url }}）</li>
          <li>单次最多 {{ formatNumber(ai.grant.max_tokens) }} token</li>
          <li class="note">{{ formatMinute(ai.grant.created_at_ms, store.filters.timezone) }} 授权</li>
        </ul>
        <div><el-button type="danger" plain @click="withdraw">收回授权</el-button></div>
      </template>
      <p v-else class="note">还没有授权。第一次在页面上点“让 AI……”时会问你。</p>
    </PageSection>

    <PageSection title="用量" :note="usage?.length ? `最近 ${usage.length} 次，一共用了 ${formatNumber(total)} token。点开一行可以看发了什么。` : null">
      <el-skeleton v-if="!usage && !error" animated :rows="6" />
      <el-table v-else-if="usage?.length" :data="usage" row-key="job_id" @expand-change="expand">
        <el-table-column type="expand">
          <template #default="{ row }">
            <p v-if="!row.current" class="note inner">这是旧版本的记录，只保留用量。</p>
            <el-skeleton v-else-if="!details[row.job_id]" animated :rows="2" class="inner" />
            <ul v-else class="plain-list inner">
              <li v-for="b in details[row.job_id].batches" :key="b.batch_id" class="cluster">
                <el-button link type="primary" @click="looking = { job: row.job_id, batch: b.batch_id }">{{ b.label }}</el-button>
                <span v-if="b.error_code" class="note">{{ batchError(b.error_code) }}</span>
              </li>
            </ul>
          </template>
        </el-table-column>
        <el-table-column label="时间" min-width="130">
          <template #default="{ row }">{{ formatMinute(row.created_at_ms, store.filters.timezone) }}</template>
        </el-table-column>
        <el-table-column label="写什么" min-width="200">
          <template #default="{ row }">{{ row.current ? row.label : (KIND_NAMES[row.kind] ?? row.kind) }}</template>
        </el-table-column>
        <el-table-column label="结果" min-width="110">
          <template #default="{ row }">{{ row.sent || row.current ? STATUS_NAMES[(row as AiUsageDto).status] : "没有发送" }}</template>
        </el-table-column>
        <el-table-column label="token" align="right" min-width="90">
          <template #default="{ row }">{{ formatNumber(row.spent_tokens) }}</template>
        </el-table-column>
      </el-table>
      <p v-else-if="usage" class="note">还没有用过。</p>
    </PageSection>

    <PageSection title="清空" note="想全部重来时用。">
      <div><el-button type="danger" plain @click="clear">清空 AI 写的内容</el-button></div>
    </PageSection>
    <AiRequestDialog v-if="looking" :key="looking.batch" :job-id="looking.job" :batch-id="looking.batch" @close="looking = null" />
  </div>
</template>

<style scoped>
p {
  margin: 0;
}
.inner {
  padding: 4px 48px;
}
</style>
