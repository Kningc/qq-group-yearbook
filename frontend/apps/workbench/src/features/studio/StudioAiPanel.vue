<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type AiArtifactDto, type RecapPlanDto } from "../../shared/api/client";
import { artifactName } from "../../shared/ai/labels";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import type { DraftSaveResult } from "./draftSave";

const props = defineProps<{ plan: RecapPlanDto; ensureSaved: () => Promise<DraftSaveResult> }>();
const emit = defineEmits<{ (e: "changed", planId: string): void }>();

const SWITCHES = [
  { key: "show_interpretation", name: "AI 解读" },
  { key: "show_awards", name: "颁奖典礼" },
  { key: "show_theatre", name: "小剧场" },
] as const;

const store = useWorkbenchStore();
const artifacts = ref<AiArtifactDto[]>([]);
const chosen = ref("");
const busy = ref(false);
const error = ref<string | null>(null);
const notice = ref<string | null>(null);

const frozen = computed(() => props.plan.status === "frozen");
const content = computed(() => props.plan.ai_content);
const attached = computed(() => content.value?.sections ?? []);
const usable = computed(() =>
  artifacts.value.filter((a) => a.mode !== "ondemand" && a.in_scope && !a.needs_regeneration && a.sections.some((s) => s.publishable)),
);

async function load(): Promise<void> {
  const dataset = props.plan.dataset_id;
  artifacts.value = [];
  if (!dataset || frozen.value) return;
  try {
    const list = await api.listAiArtifacts(dataset);
    if (props.plan.dataset_id !== dataset) return;
    artifacts.value = list;
    if (!usable.value.some((a) => a.artifact_id === chosen.value)) {
      chosen.value = usable.value[0]?.artifact_id ?? "";
    }
  } catch (err) {
    error.value = errorText(err);
  }
}

/** Unsaved edits are stored first: every AI change writes a new version of the same draft. */
async function change(call: () => Promise<string | null>): Promise<void> {
  busy.value = true;
  error.value = null;
  notice.value = null;
  try {
    if ((await props.ensureSaved()) !== "saved") return;
    notice.value = await call();
    emit("changed", props.plan.plan_id);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

const attach = () =>
  change(async () => {
    const res = await api.attachPlanAi(props.plan.plan_id, chosen.value);
    return res.skipped.length
      ? `已放入 ${res.attached} 段，另有 ${res.skipped.length} 段未通过核验或待复核，没有放入。`
      : `已放入 ${res.attached} 段。`;
  });
const toggle = (key: (typeof SWITCHES)[number]["key"], value: boolean) =>
  change(async () => {
    await api.patchPlanAi(props.plan.plan_id, { [key]: value });
    return null;
  });
const clear = () =>
  change(async () => {
    const ids = attached.value.map((s) => s.section_id);
    await api.patchPlanAi(props.plan.plan_id, { remove_section_ids: ids });
    return "已移出全部 AI 文案。";
  });

watch(() => [props.plan.plan_id, props.plan.status], load, { immediate: true });
</script>

<template>
  <section class="stack" data-testid="studio-ai">
    <h4>AI 文案（{{ attached.length }} 段）</h4>
    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <p v-if="notice" class="banner-ok" role="status">{{ notice }}</p>
    <template v-if="!frozen">
      <div v-if="usable.length" class="row">
        <select v-model="chosen" aria-label="选择文案">
          <option v-for="a in usable" :key="a.artifact_id" :value="a.artifact_id">
            {{ artifactName(a, store.filters.timezone) }}（{{ a.sections.filter((s) => s.publishable).length }} 段可用）
          </option>
        </select>
        <button type="button" :disabled="busy || !chosen" @click="attach">放入报告</button>
      </div>
      <p v-else class="hint">
        没有可以放入的文案。不用 AI 报告也是完整的。
        <button type="button" @click="store.activeTab = 'ai'">打开 AI 叙事</button>
      </p>
    </template>
    <template v-if="attached.length">
      <div class="row">
        <label v-for="s in SWITCHES" :key="s.key" class="check">
          <input
            type="checkbox"
            :checked="content?.[s.key] ?? true"
            :disabled="busy || frozen"
            @change="toggle(s.key, ($event.target as HTMLInputElement).checked)"
          >{{ s.name }}
        </label>
      </div>
      <p class="hint">关闭的栏目不会写进任何导出文件。</p>
      <div v-if="!frozen" class="row">
        <button type="button" :disabled="busy" @click="clear">移出全部</button>
      </div>
    </template>
  </section>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
