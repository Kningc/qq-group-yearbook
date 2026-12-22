<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import { api, type AiArtifactDto, type AiJobResponse, type AiPreviewRequest } from "../api/client";
import { errorText } from "../labels";
import AiPreviewDialog from "./AiPreviewDialog.vue";
import AiSectionView from "./AiSectionView.vue";
import { coverageText } from "./labels";

/** One-click reading of the event, pair, or comparison on screen; always previewed first. */
const props = defineProps<{ request: Omit<AiPreviewRequest, "mode">; label?: string }>();

const store = useWorkbenchStore();
const pending = ref<AiJobResponse | null>(null);
const result = ref<AiArtifactDto | null>(null);
const busy = ref(false);
const error = ref<string | null>(null);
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
    <button type="button" :disabled="busy" @click="start">
      {{ busy ? "正在准备预览…" : (label ?? "用 AI 解读") }}
    </button>
    <p v-if="error" class="banner-err" role="alert">
      {{ error }}
      <button v-if="error.includes('未开启') || error.includes('还没有配置')" type="button" @click="store.activeTab = 'ai'">
        去设置
      </button>
    </p>
    <section v-if="result" class="reading" aria-label="AI 解读结果">
      <div class="row between">
        <h4>AI 解读</h4>
        <button type="button" @click="result = null">收起</button>
      </div>
      <p class="hint">{{ coverageText(result.coverage) }}。模型可能误读，请点开证据核对。</p>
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

<style scoped src="./ai.css"></style>
<style scoped>
.ai-read {
  display: grid;
  gap: 10px;
  justify-items: start;
}
.reading {
  width: 100%;
  padding: 14px 16px;
  border-radius: 10px;
  background: #f8fafc;
  display: grid;
  gap: 12px;
}
</style>
