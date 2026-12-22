<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import { useRouter } from "vue-router";
import AiPreviewDialog from "../../shared/ai/AiPreviewDialog.vue";
import {
  api,
  type AiArtifactDto,
  type AiConfigResponse,
  type AiJobResponse,
} from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import { useTabQuery } from "../../shared/composables/useTabQuery";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import AiGeneratePanel from "./AiGeneratePanel.vue";
import AiJobList from "./AiJobList.vue";
import AiReviewDesk from "./AiReviewDesk.vue";
import AiSettingsPanel from "./AiSettingsPanel.vue";
import VlmPanel from "./VlmPanel.vue";

const TABS = [
  { id: "generate", name: "生成" },
  { id: "jobs", name: "任务" },
  { id: "review", name: "文案复核" },
  { id: "images", name: "图片说明" },
  { id: "settings", name: "设置" },
] as const;

const store = useWorkbenchStore();
const router = useRouter();
const tab = useTabQuery(TABS.map((t) => t.id));
const config = ref<AiConfigResponse | null>(null);
const jobs = ref<AiJobResponse[]>([]);
const artifacts = ref<AiArtifactDto[]>([]);
const selected = ref<string | null>(null);
const dialog = ref<AiJobResponse | null>(null);
const revision = ref(0);
const busy = ref(false);
const error = ref<string | null>(null);
let seq = 0;
let timer: ReturnType<typeof setTimeout> | undefined;

async function load(): Promise<void> {
  const dataset = store.activeDatasetId;
  const mine = ++seq;
  clearTimeout(timer);
  try {
    config.value ??= await api.getAiConfig();
    if (!dataset) return;
    const [jobList, artifactList] = await Promise.all([
      api.listAiJobs(dataset),
      api.listAiArtifacts(dataset),
    ]);
    if (mine !== seq) return;
    jobs.value = jobList;
    artifacts.value = artifactList;
    selected.value ||= artifactList[0]?.artifact_id ?? null;
    if (jobList.some((j) => j.status === "RUNNING")) timer = setTimeout(() => void load(), 1500);
  } catch (err) {
    if (mine === seq) error.value = errorText(err);
  }
}

async function act(call: () => Promise<unknown>): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    await call();
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
    await load();
  }
}

function show(artifactId: string | null): void {
  if (!artifactId) return;
  selected.value = artifactId;
  tab.value = "review";
}

async function finished(job: AiJobResponse): Promise<void> {
  dialog.value = null;
  revision.value += 1;
  await load();
  show(job.artifact_id);
}

watch(
  () => store.activeDatasetId,
  () => {
    dialog.value = null;
    selected.value = null;
    jobs.value = [];
    artifacts.value = [];
    error.value = null;
    void load();
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  seq += 1;
  clearTimeout(timer);
});
</script>

<template>
  <div class="ai">
    <el-tabs v-model="tab">
      <el-tab-pane v-for="t in TABS" :key="t.id" :name="t.id" :label="t.name" />
    </el-tabs>
    <ErrorNotice :message="error" />

    <AiSettingsPanel v-if="tab === 'settings'" @changed="config = $event" />
    <el-empty v-else-if="!store.activeDatasetId" description="还没有可以使用的数据集">
      <el-button type="primary" @click="router.push({ name: 'imports' })">去导入聊天记录</el-button>
    </el-empty>
    <template v-else-if="config">
      <el-empty v-if="tab === 'generate' && !config.enabled" description="AI 功能没有开启" data-testid="ai-off">
        <p class="note off">
          统计、分析和离线报告都不需要 AI。想要群史、短评、颁奖或小剧场时，再填写自己的模型服务并开启。
        </p>
        <el-button type="primary" @click="tab = 'settings'">去设置</el-button>
      </el-empty>
      <AiGeneratePanel v-else-if="tab === 'generate'" :config="config" @preview="dialog = $event" />
      <AiJobList
        v-else-if="tab === 'jobs'"
        :jobs="jobs"
        :busy="busy"
        :timezone="store.filters.timezone"
        @open="dialog = $event"
        @retry="(job, id) => act(() => api.retryAiJob(job.job_id, [id]))"
        @cancel="(job) => act(() => api.cancelJob(job.job_id))"
        @result="show($event.artifact_id)"
      />
      <AiReviewDesk
        v-else-if="tab === 'review'"
        :artifacts="artifacts"
        :selected-id="selected"
        @select="selected = $event || null"
        @preview="dialog = $event"
        @changed="load"
      />
      <VlmPanel v-else :enabled="config.enabled" :revision="revision" @preview="dialog = $event" />
    </template>

    <AiPreviewDialog
      v-if="dialog && store.activeGroupId"
      :key="dialog.job_id"
      :initial="dialog"
      :group-id="store.activeGroupId"
      @close="
        dialog = null;
        load();
      "
      @finished="finished"
    />
  </div>
</template>

<style scoped>
.ai {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 28px;
}
.off {
  margin: 0 auto 16px;
}
</style>
