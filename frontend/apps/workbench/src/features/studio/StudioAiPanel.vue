<script setup lang="ts">
import { ElMessage } from "element-plus";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { api, type AiArtifactDto, type RecapPlanDto } from "../../shared/api/client";
import { artifactName } from "../../shared/ai/labels";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import type { DraftSaveResult } from "./usePlanEditor";

const props = defineProps<{ plan: RecapPlanDto; ensureSaved: () => Promise<DraftSaveResult> }>();
const emit = defineEmits<{ (e: "changed", planId: string): void }>();

const SWITCHES = [
  { key: "show_interpretation", name: "AI 解读" },
  { key: "show_awards", name: "颁奖典礼" },
  { key: "show_theatre", name: "小剧场" },
] as const;

const store = useWorkbenchStore();
const router = useRouter();
const artifacts = ref<AiArtifactDto[]>([]);
const chosen = ref("");
const busy = ref(false);
const error = ref<string | null>(null);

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
  try {
    if ((await props.ensureSaved()) !== "saved") return;
    const done = await call();
    if (done) ElMessage.success(done);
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
    <ErrorNotice :message="error" />
    <template v-if="!frozen">
      <template v-if="usable.length">
        <el-select v-model="chosen" aria-label="选择文案">
          <el-option
            v-for="a in usable"
            :key="a.artifact_id"
            :value="a.artifact_id"
            :label="`${artifactName(a, store.filters.timezone)}（${a.sections.filter((s) => s.publishable).length} 段可用）`"
          />
        </el-select>
        <div><el-button type="primary" plain :disabled="!chosen" :loading="busy" @click="attach">放入报告</el-button></div>
      </template>
      <template v-else>
        <p class="note">没有可以放入的文案。不用 AI，报告也是完整的。</p>
        <div><el-button @click="router.push({ name: 'ai' })">打开 AI 叙事</el-button></div>
      </template>
    </template>
    <template v-if="attached.length">
      <h3 class="subhead">报告里有 {{ attached.length }} 段 AI 文案，显示：</h3>
      <div class="stack switches">
        <el-checkbox
          v-for="s in SWITCHES"
          :key="s.key"
          :model-value="content?.[s.key] ?? true"
          :disabled="busy || frozen"
          @change="toggle(s.key, Boolean($event))"
        >
          {{ s.name }}
        </el-checkbox>
      </div>
      <p class="note">取消勾选的部分不会写进任何导出文件。</p>
      <div v-if="!frozen"><el-button :disabled="busy" @click="clear">移出全部</el-button></div>
    </template>
    <p v-else-if="frozen" class="note">这份报告没有 AI 文案。</p>
  </section>
</template>

<style scoped>
.switches {
  gap: 0;
}
</style>
