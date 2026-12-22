<script setup lang="ts">
import { ElMessageBox } from "element-plus";
import { computed, reactive, ref, watch } from "vue";
import {
  api,
  type AiArtifactDetailResponse,
  type AiArtifactDto,
  type AiJobResponse,
  type AiSectionDto,
} from "../../shared/api/client";
import AiSectionView from "../../shared/ai/AiSectionView.vue";
import { artifactName, coverageText } from "../../shared/ai/labels";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{ artifacts: AiArtifactDto[]; selectedId: string | null }>();
const emit = defineEmits<{
  (e: "select", artifactId: string): void;
  (e: "preview", job: AiJobResponse): void;
  (e: "changed"): void;
}>();

const KIND_NAMES: Record<AiSectionDto["kind"], string> = {
  microcopy: "卡片短评",
  closing: "结语",
  keyword: "群关键词",
  atmosphere: "氛围变化",
  stage: "阶段回顾",
  chronicle: "大事记",
  meme: "梗的流行与消退",
  role: "人物志",
  highlight: "名场面",
  insight: "解读",
  award: "颁奖典礼",
  theatre: "小剧场",
};
const ORIGIN_NAMES: Record<string, string> = {
  generated: "生成",
  edited: "编辑",
  regenerated: "重写",
};
const FILTERS = [
  { value: "all", label: "全部" },
  { value: "todo", label: "待处理" },
  { value: "ready", label: "可以使用" },
];

const store = useWorkbenchStore();
const detail = ref<AiArtifactDetailResponse | null>(null);
const filter = ref<"all" | "todo" | "ready">("all");
const editing = ref<string | null>(null);
/** Quotes and lines are edited row by row: their text may contain colons, bars, or line breaks. */
const draft = reactive({
  title: "",
  text: "",
  evidence: "",
  quotes: [] as { msg_id: string; text: string }[],
  lines: [] as { speaker: string; text: string }[],
});
const busy = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const artifact = computed(() => detail.value?.artifact ?? null);
const ready = computed(() => artifact.value?.sections.filter((s) => s.publishable).length ?? 0);
const groups = computed(() => {
  const out: { kind: AiSectionDto["kind"]; sections: AiSectionDto[] }[] = [];
  for (const s of artifact.value?.sections ?? []) {
    if (filter.value === "ready" && !s.publishable) continue;
    if (filter.value === "todo" && (s.publishable || s.review === "rejected")) continue;
    const last = out.at(-1);
    if (last?.kind === s.kind) last.sections.push(s);
    else out.push({ kind: s.kind, sections: [s] });
  }
  return out;
});

async function run(call: () => Promise<AiArtifactDetailResponse>): Promise<boolean> {
  const mine = ++seq;
  busy.value = true;
  error.value = null;
  try {
    const next = await call();
    if (mine === seq) detail.value = next;
    return true;
  } catch (err) {
    if (mine === seq) error.value = errorText(err);
    return false;
  } finally {
    if (mine === seq) busy.value = false;
  }
}

async function change(call: () => Promise<AiArtifactDetailResponse>): Promise<void> {
  if (!(await run(call))) return;
  editing.value = null;
  emit("changed");
  if (artifact.value && artifact.value.artifact_id !== props.selectedId) {
    emit("select", artifact.value.artifact_id);
  }
}

const review = (s: AiSectionDto, decision: "approved" | "rejected" | "pending") =>
  change(() => api.reviewAiSection(artifact.value!.artifact_id, s.section_id, decision));

function edit(s: AiSectionDto): void {
  editing.value = s.section_id;
  Object.assign(draft, {
    title: s.title,
    text: s.text,
    evidence: s.evidence_ids.join("\n"),
    quotes: s.quotes.map(({ msg_id, text }) => ({ msg_id, text })),
    lines: s.lines.map(({ speaker, text }) => ({ speaker, text })),
  });
}

const saveEdit = (s: AiSectionDto) =>
  change(() =>
    api.verifyAiArtifact(artifact.value!.artifact_id, [
      {
        section_id: s.section_id,
        title: draft.title,
        text: draft.text,
        ...(s.kind === "theatre"
          ? { lines: draft.lines }
          : {
              evidence_ids: draft.evidence.split(/\s+/).filter(Boolean),
              quotes: draft.quotes,
            }),
      },
    ]),
  );

async function regenerate(s: AiSectionDto): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    emit("preview", await api.regenerateAiSection(artifact.value!.artifact_id, s.section_id));
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function remove(): Promise<void> {
  const id = artifact.value?.artifact_id;
  if (!id) return;
  const ok = await ElMessageBox.confirm("全部版本都会删除。已经放进报告的副本不受影响。", "删除这份文案？", {
    confirmButtonText: "删除",
    cancelButtonText: "取消",
  }).catch(() => null);
  if (!ok) return;
  busy.value = true;
  try {
    await api.deleteAiArtifact(id);
    detail.value = null;
    emit("select", "");
    emit("changed");
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

watch(
  () => props.selectedId,
  (id) => {
    editing.value = null;
    if (!id) {
      seq += 1;
      detail.value = null;
    } else if (id !== artifact.value?.artifact_id) void run(() => api.getAiArtifact(id));
  },
  { immediate: true },
);
</script>

<template>
  <el-empty v-if="!artifacts.length" description="还没有文案，生成完成后会出现在这里" />
  <div v-else class="page-stack">
    <div class="stack">
      <div class="cluster cluster--end">
        <label class="labelled">
          文案
          <el-select
            :model-value="artifacts.find((a) => a.lineage_id === artifact?.lineage_id)?.artifact_id"
            aria-label="文案"
            class="pick"
            @update:model-value="emit('select', $event)"
          >
            <el-option v-for="a in artifacts" :key="a.artifact_id" :value="a.artifact_id" :label="artifactName(a, store.filters.timezone)" />
          </el-select>
        </label>
        <label v-if="detail" class="labelled">
          版本
          <el-select :model-value="artifact?.artifact_id" aria-label="版本" class="pick pick--small" @update:model-value="emit('select', $event)">
            <el-option
              v-for="v in detail.versions"
              :key="v.artifact_id"
              :value="v.artifact_id"
              :label="`第 ${v.version} 版（${ORIGIN_NAMES[v.origin] ?? v.origin}）`"
            />
          </el-select>
        </label>
        <el-segmented v-if="artifact" v-model="filter" :options="FILTERS" aria-label="筛选段落" />
        <el-button v-if="artifact" type="danger" plain :disabled="busy" @click="remove">删除</el-button>
      </div>
      <template v-if="artifact">
        <p class="note">
          {{ coverageText(artifact.coverage) }}。{{ artifact.sections.length }} 段中有 {{ ready }} 段可以放进报告。<template
            v-if="!artifact.is_latest"
          >
            这是旧版本，只能查看。
          </template>
        </p>
        <el-alert
          v-if="artifact.needs_regeneration"
          type="error"
          show-icon
          :closable="false"
          title="这份文案由旧版本生成，无法确认模型读过哪些消息，所以只能查看。需要使用时，请到“生成”里重新生成整份。"
        />
        <el-alert
          v-else-if="!artifact.in_scope"
          type="warning"
          show-icon
          :closable="false"
          title="这份文案的时间范围和当前数据集不同，不能放进报告。需要时请按当前范围重新生成。"
        />
        <el-alert v-if="artifact.captions_stale" type="warning" show-icon :closable="false" title="写作时用到的图片说明已经更新或清空，建议重新生成。" />
      </template>
      <ErrorNotice :message="error" />
    </div>

    <PageSection v-for="(g, gi) in groups" :key="gi" :title="KIND_NAMES[g.kind]" :data-kind="g.kind">
      <AiSectionView v-for="s in g.sections" :key="s.section_id" :section="s">
        <div v-if="artifact?.is_latest && !artifact.needs_regeneration && editing !== s.section_id" class="cluster">
          <el-button
            v-if="s.status === 'passed' && s.requires_human_review && s.review !== 'approved'"
            type="primary"
            :disabled="busy"
            @click="review(s, 'approved')"
          >
            批准
          </el-button>
          <el-button v-if="s.status === 'passed' && s.review !== 'rejected'" :disabled="busy" @click="review(s, 'rejected')">驳回</el-button>
          <el-button v-if="s.review === 'rejected'" :disabled="busy" @click="review(s, 'pending')">撤销驳回</el-button>
          <el-button :disabled="busy" @click="edit(s)">编辑</el-button>
          <el-button :disabled="busy" @click="regenerate(s)">重新生成这一段</el-button>
        </div>
        <form v-if="editing === s.section_id" class="stack editor" @submit.prevent="saveEdit(s)">
          <label class="labelled">标题<el-input v-model="draft.title" maxlength="200" /></label>
          <label class="labelled">正文<el-input v-model="draft.text" type="textarea" :rows="4" maxlength="4000" /></label>
          <template v-if="s.kind === 'theatre'">
            <div v-for="(line, i) in draft.lines" :key="i" class="pair">
              <label class="labelled side">角色 {{ i + 1 }}<el-input v-model="line.speaker" /></label>
              <label class="labelled main">台词 {{ i + 1 }}<el-input v-model="line.text" type="textarea" :rows="1" /></label>
              <el-button :aria-label="`删除第 ${i + 1} 句`" @click="draft.lines.splice(i, 1)">删除</el-button>
            </div>
            <div><el-button @click="draft.lines.push({ speaker: '', text: '' })">添加一句</el-button></div>
          </template>
          <template v-else>
            <label class="labelled">证据消息 ID（每行一个）<el-input v-model="draft.evidence" type="textarea" :rows="3" /></label>
            <div v-for="(q, i) in draft.quotes" :key="i" class="pair">
              <label class="labelled side">原话 {{ i + 1 }} 的消息 ID<el-input v-model="q.msg_id" /></label>
              <label class="labelled main">原话 {{ i + 1 }}<el-input v-model="q.text" type="textarea" :rows="1" /></label>
              <el-button :aria-label="`删除第 ${i + 1} 条原话`" @click="draft.quotes.splice(i, 1)">删除</el-button>
            </div>
            <div><el-button @click="draft.quotes.push({ msg_id: '', text: '' })">添加原话</el-button></div>
          </template>
          <p class="note">
            花括号里的内容代表成员和数字，会自动换成当前名称和本地统计，请保留。直接写成员名字也会自动对应。
          </p>
          <div class="cluster">
            <el-button native-type="submit" type="primary" :disabled="busy">保存并重新核验</el-button>
            <el-button @click="editing = null">放弃修改</el-button>
          </div>
        </form>
      </AiSectionView>
    </PageSection>
  </div>
</template>

<style scoped>
.pick {
  width: 300px;
}
.pick--small {
  width: 160px;
}
.editor {
  padding: 16px;
  border-radius: 8px;
  background: var(--fill);
}
.pair {
  display: flex;
  align-items: flex-end;
  gap: 10px;
}
.side {
  flex: 0 1 220px;
}
.main {
  flex: 1 1 0;
}
</style>
