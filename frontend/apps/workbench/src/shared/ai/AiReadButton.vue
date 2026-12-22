<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useWorkbenchStore } from "../../stores/workbench";
import { api, type AiArtifactDto, type AiJobResponse, type AiPreviewRequest } from "../api/client";
import ErrorNotice from "../components/ErrorNotice.vue";
import { errorText } from "../labels";
import AiPreviewDialog from "./AiPreviewDialog.vue";
import AiSectionView from "./AiSectionView.vue";
import { coverageText } from "./labels";

/** One-click reading of the event, pair, or comparison on screen; always previewed first. */
const props = defineProps<{ request: Omit<AiPreviewRequest, "mode">; label?: string }>();

const store = useWorkbenchStore();
const router = useRouter();
const pending = ref<AiJobResponse | null>(null);
const result = ref<AiArtifactDto | null>(null);
const busy = ref(false);
const error = ref<string | null>(null);
const needsSetup = computed(() => /未开启|还没有配置/.test(error.value ?? ""));
const key = computed(() => JSON.stringify([store.activeDatasetId, props.request]));

async function start(): Promise<void> {
  const dataset = store.activeDatasetId;
  const asked = key.value;
  if (!dataset) return;
  busy.value = true;
  error.value = null;
  try {
    const job = await api.previewAi(dataset, { mode: "ondemand", ...props.request });
    if (key.value === asked) pending.value = job;
  } catch (err) {
    if (key.value === asked) error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function finish(job: AiJobResponse): Promise<void> {
  const asked = key.value;
  pending.value = null;
  if (!job.artifact_id) return;
  try {
    const detail = await api.getAiArtifact(job.artifact_id);
    if (key.value === asked) result.value = detail.artifact;
  } catch (err) {
    error.value = errorText(err);
  }
}

// A reading belongs to one selection; never leave it next to another one.
watch(key, () => {
  pending.value = null;
  result.value = null;
  error.value = null;
});
</script>

<template>
  <div class="ai-read">
    <el-button :loading="busy" @click="start">{{ label ?? "用 AI 解读" }}</el-button>
    <ErrorNotice :message="error">
      <el-button v-if="needsSetup" link type="primary" @click="router.push({ name: 'ai', query: { tab: 'settings' } })">去设置</el-button>
    </ErrorNotice>
    <section v-if="result" class="stack reading" aria-label="AI 解读结果">
      <div class="cluster cluster--between">
        <h3 class="subhead">AI 解读</h3>
        <el-button link type="primary" @click="result = null">收起</el-button>
      </div>
      <p class="note">{{ coverageText(result.coverage) }}。模型可能误读，请点开证据核对。</p>
      <AiSectionView v-for="s in result.sections" :key="s.section_id" :section="s" />
    </section>
    <AiPreviewDialog
      v-if="pending && store.activeGroupId"
      :initial="pending"
      :group-id="store.activeGroupId"
      @close="pending = null"
      @finished="finish"
    />
  </div>
</template>

<style scoped>
.ai-read {
  display: grid;
  gap: 10px;
  justify-items: start;
  min-width: 0;
}
.reading {
  width: 100%;
  padding: 16px;
  border-radius: 8px;
  background: var(--fill);
}
</style>
