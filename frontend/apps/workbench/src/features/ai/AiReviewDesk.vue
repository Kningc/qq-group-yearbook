<script setup lang="ts">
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
  { id: "all", name: "全部" },
  { id: "todo", name: "待处理" },
  { id: "ready", name: "可发布" },
] as const;

const store = useWorkbenchStore();
const detail = ref<AiArtifactDetailResponse | null>(null);
const filter = ref<(typeof FILTERS)[number]["id"]>("all");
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
  if (!id || !window.confirm("删除这份文案的全部版本？已放进报告的副本不受影响。")) return;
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
  <p v-if="!artifacts.length" class="panel hint">还没有文案。生成完成后会出现在这里。</p>
  <div v-else class="stack">
    <section class="panel stack">
      <div class="row">
        <label class="field">
          文案
          <select
            :value="artifacts.find((a) => a.lineage_id === artifact?.lineage_id)?.artifact_id ?? ''"
            @change="emit('select', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="a in artifacts" :key="a.artifact_id" :value="a.artifact_id">
              {{ artifactName(a, store.filters.timezone) }}
            </option>
          </select>
        </label>
        <label v-if="detail" class="field">
          版本
          <select
            :value="artifact?.artifact_id"
            @change="emit('select', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="v in detail.versions" :key="v.artifact_id" :value="v.artifact_id">
              第 {{ v.version }} 版（{{ ORIGIN_NAMES[v.origin] ?? v.origin }}）
            </option>
          </select>
        </label>
        <button v-if="artifact" type="button" class="btn-danger" :disabled="busy" @click="remove">删除</button>
      </div>
      <template v-if="artifact">
        <p class="hint">
          {{ coverageText(artifact.coverage) }} · {{ artifact.sections.length }} 段中有 {{ ready }} 段可以放进报告。
        </p>
        <p v-if="!artifact.is_latest" class="hint">这是旧版本，只能查看。</p>
        <p v-if="artifact.needs_regeneration" class="banner-err" role="alert">
          这份文案由旧版本生成，无法确认模型读过哪些消息。它只能查看，不能编辑、批准、重写或放进报告，请到“生成”里重新生成整份。
        </p>
        <p v-else-if="!artifact.in_scope" class="banner-err">
          这份文案的时间范围与当前数据集不同，不能放进报告。需要时请按当前范围重新生成。
        </p>
        <p v-if="artifact.captions_stale" class="banner-err">
          写作时用到的图片说明已更新或清空，建议重新生成。
        </p>
        <div class="row" role="group" aria-label="筛选段落">
          <button
            v-for="f in FILTERS"
            :key="f.id"
            type="button"
            :aria-pressed="filter === f.id"
            :class="{ 'btn-primary': filter === f.id }"
            @click="filter = f.id"
          >
            {{ f.name }}
          </button>
        </div>
      </template>
      <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    </section>

    <section v-for="(g, gi) in groups" :key="gi" class="panel stack" :data-kind="g.kind">
      <h3>{{ KIND_NAMES[g.kind] }}</h3>
      <AiSectionView v-for="s in g.sections" :key="s.section_id" :section="s">
        <template v-if="artifact?.is_latest && !artifact.needs_regeneration && editing !== s.section_id">
          <div class="row">
            <button
              v-if="s.status === 'passed' && s.requires_human_review && s.review !== 'approved'"
              type="button"
              class="btn-primary"
              :disabled="busy"
              @click="review(s, 'approved')"
            >
              批准
            </button>
            <button
              v-if="s.status === 'passed' && s.review !== 'rejected'"
              type="button"
              :disabled="busy"
              @click="review(s, 'rejected')"
            >
              驳回
            </button>
            <button v-if="s.review === 'rejected'" type="button" :disabled="busy" @click="review(s, 'pending')">
              撤销驳回
            </button>
            <button type="button" :disabled="busy" @click="edit(s)">编辑</button>
            <button type="button" :disabled="busy" @click="regenerate(s)">重新生成这一段</button>
          </div>
        </template>
        <form v-if="editing === s.section_id" class="stack editor" @submit.prevent="saveEdit(s)">
          <label class="field">标题<input v-model="draft.title" maxlength="200"></label>
          <label class="field">正文<textarea v-model="draft.text" rows="4" maxlength="4000" /></label>
          <template v-if="s.kind === 'theatre'">
            <div v-for="(line, i) in draft.lines" :key="i" class="row pair">
              <label class="field side">角色 {{ i + 1 }}<input v-model="line.speaker"></label>
              <label class="field main">台词 {{ i + 1 }}<textarea v-model="line.text" rows="1" /></label>
              <button type="button" :aria-label="`删除第 ${i + 1} 句`" @click="draft.lines.splice(i, 1)">删除</button>
            </div>
            <div class="row">
              <button type="button" @click="draft.lines.push({ speaker: '', text: '' })">添加一句</button>
            </div>
          </template>
          <template v-else>
            <label class="field">证据消息 ID（每行一个）<textarea v-model="draft.evidence" rows="3" /></label>
            <div v-for="(q, i) in draft.quotes" :key="i" class="row pair">
              <label class="field side">原话 {{ i + 1 }} 的消息 ID<input v-model="q.msg_id"></label>
              <label class="field main">原话 {{ i + 1 }}<textarea v-model="q.text" rows="1" /></label>
              <button type="button" :aria-label="`删除第 ${i + 1} 条原话`" @click="draft.quotes.splice(i, 1)">删除</button>
            </div>
            <div class="row">
              <button type="button" @click="draft.quotes.push({ msg_id: '', text: '' })">添加原话</button>
            </div>
          </template>
          <p class="hint">
            花括号里的内容是成员和数字的占位，会自动换成当前名称和本地统计，请保留。直接写成员名字也会自动绑定。
          </p>
          <div class="row">
            <button type="submit" class="btn-primary" :disabled="busy">保存并重新核验</button>
            <button type="button" @click="editing = null">放弃修改</button>
          </div>
        </form>
      </AiSectionView>
    </section>
  </div>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
<style scoped>
.row {
  align-items: end;
}
.pair {
  flex-wrap: nowrap;
}
.side {
  flex: 0 1 220px;
}
.main {
  flex: 1 1 0;
}
.editor {
  padding: 14px;
  background: #f8fafc;
  border-radius: 8px;
}
</style>
