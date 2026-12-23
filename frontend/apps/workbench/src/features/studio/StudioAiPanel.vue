<script setup lang="ts">
/** Lets the AI pick content and write comments for this draft. Everything it does can be undone. */
import { ElMessage } from "element-plus";
import { computed, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  api,
  type PlanAiContentDto,
  type PlanAiSectionDto,
  type RecapModuleDto,
  type RecapPlanDto,
} from "../../shared/api/client";
import { useMembers } from "../../shared/composables/useMembers";
import { errorText } from "../../shared/labels";
import { useQuips } from "../../shared/ai/useQuips";
import { useAiStore } from "../../stores/ai";
import { withBlock } from "./blockConfig";
import type { DraftSaveResult } from "./usePlanEditor";

interface Proposal {
  picks: Record<string, string[]>;
  quips: Record<string, string>;
  epilogue: string;
  awards: { member_key: string; title: string; text: string }[];
  theatre: { title: string; text: string; lines: { speaker: string; text: string }[] } | null;
}
interface Draft {
  modules: RecapModuleDto[];
  epilogue: string;
  content: PlanAiContentDto;
}

const props = defineProps<{
  plan: RecapPlanDto;
  frozen: boolean;
  ensureSaved: () => Promise<DraftSaveResult>;
}>();
const modules = defineModel<RecapModuleDto[]>("modules", { required: true });
const epilogue = defineModel<string>("epilogue", { required: true });
const content = defineModel<PlanAiContentDto>("content", { required: true });

const ai = useAiStore();
const quips = useQuips();
const router = useRouter();
const member = useMembers();
const wish = reactive({ picks: true, words: true, awards: true, theatre: false, world: "" });
/** The draft before the last proposal went in. */
const before = ref<Draft | null>(null);
const summary = ref("");
const busy = computed(() => ai.starting || ai.isWriting("report", props.plan.plan_id));

const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;
const sections = computed(() => content.value.sections ?? []);
const awards = computed(() => sections.value.filter((s) => s.kind === "award"));
const scene = computed(() => sections.value.find((s) => s.kind === "theatre") ?? null);
/** Pieces attached by older versions can only be taken out. */
const old = computed(() => sections.value.filter((s) => s.kind !== "award" && s.kind !== "theatre"));

async function ask(): Promise<void> {
  // The request is built from the stored draft, so it must be what is on screen.
  if ((await props.ensureSaved()) !== "saved") return;
  await ai.generate(
    {
      kind: "report",
      targets: [props.plan.plan_id],
      awards: wish.awards,
      theatre: wish.theatre,
      theatre_world: wish.theatre ? wish.world : "",
    },
    () => void take(),
  );
}

async function take(): Promise<void> {
  const planId = props.plan.plan_id;
  if (!props.plan.dataset_id) return;
  try {
    const notes = await api.listAiNotes(props.plan.dataset_id);
    const found = notes.find((n) => n.kind === "report" && n.target_id === planId);
    if (found && props.plan.plan_id === planId) apply(found.data as unknown as Proposal);
  } catch (err) {
    ElMessage.error(errorText(err));
  }
}

function apply(p: Proposal): void {
  before.value = copy({ modules: modules.value, epilogue: epilogue.value, content: content.value });
  const done: string[] = [];
  const next = copy(modules.value);
  if (wish.picks) {
    for (const [path, keys] of Object.entries(p.picks)) {
      const [card, block] = path.split("/");
      const mod = next.find((m) => m.id === card);
      if (mod) mod.blocks = withBlock(mod.blocks ?? {}, block, { picks: keys });
    }
    done.push(`挑好了 ${Object.keys(p.picks).length} 处内容`);
  }
  if (wish.words) {
    for (const mod of next) if (p.quips[mod.id]) mod.ai_copy = p.quips[mod.id];
    if (p.epilogue) epilogue.value = p.epilogue;
    done.push(`写了 ${Object.keys(p.quips).length} 句短评和结语`);
  }
  modules.value = next;
  const kept = sections.value.filter(
    (s) => !(p.awards.length && s.kind === "award") && !(p.theatre && s.kind === "theatre"),
  );
  const fresh: PlanAiSectionDto[] = p.awards.map((a, i) => ({
    section_id: `award_${Date.now()}_${i}`,
    kind: "award",
    title: a.title,
    text: a.text,
    subject_member_key: a.member_key,
  }));
  if (fresh.length) done.push(`发了 ${fresh.length} 个奖`);
  if (p.theatre) {
    fresh.push({ section_id: `theatre_${Date.now()}`, kind: "theatre", ...p.theatre });
    done.push("写了一段小剧场");
  }
  content.value = {
    ...content.value,
    sections: [...kept, ...fresh],
    // Asked for just now, so an old switch must not hide them.
    show_awards: content.value.show_awards || p.awards.length > 0,
    show_theatre: content.value.show_theatre || Boolean(p.theatre),
  };
  summary.value = `${done.join("，")}。都已放进草稿，可以在“章节”里接着改。`;
}
function undo(): void {
  if (!before.value) return;
  modules.value = before.value.modules;
  epilogue.value = before.value.epilogue;
  content.value = before.value.content;
  before.value = null;
  summary.value = "";
}
const remove = (ids: string[]) => {
  content.value = { ...content.value, sections: sections.value.filter((s) => !ids.includes(s.section_id)) };
};
const edit = (id: string, change: Partial<PlanAiSectionDto>) => {
  content.value = {
    ...content.value,
    sections: sections.value.map((s) => (s.section_id === id ? { ...s, ...change } : s)),
  };
};
watch(
  () => props.plan.plan_id,
  () => {
    before.value = null;
    summary.value = "";
  },
);
</script>

<template>
  <section class="stack panel" data-testid="studio-ai">
    <template v-if="!frozen">
      <div class="stack">
        <h3 class="subhead">让 AI 帮你编</h3>
        <div class="stack wishes">
          <el-checkbox v-model="wish.picks">挑词、梗、表情和名场面</el-checkbox>
          <el-checkbox v-model="wish.words">给每章写一句短评，再写结语</el-checkbox>
          <el-checkbox v-model="wish.awards">颁几个好笑的奖</el-checkbox>
          <el-checkbox v-model="wish.theatre">编一段虚构的小剧场</el-checkbox>
          <el-input v-if="wish.theatre" v-model="wish.world" maxlength="300" placeholder="小剧场的世界观，例如：海边灯塔里的值夜人" aria-label="小剧场的世界观" />
        </div>
        <div class="cluster">
          <el-button
            type="primary"
            :loading="busy"
            :disabled="!wish.picks && !wish.words && !wish.awards && !wish.theatre"
            @click="ask"
          >
            {{ busy ? "正在编" : "开始" }}
          </el-button>
          <el-button v-if="before" @click="undo">撤销这次改动</el-button>
        </div>
        <p v-if="summary" role="status">{{ summary }}</p>
        <p v-else class="note">
          先在
          <el-button link type="primary" @click="router.push({ name: 'events' })">事件与名场面</el-button>、
          <el-button link type="primary" @click="router.push({ name: 'topics' })">话题与词库</el-button>和
          <el-button link type="primary" @click="router.push({ name: 'members' })">成员</el-button>
          里让 AI 整理过，这里会编得更好。不发送聊天原文，约 1 万 token。
        </p>
      </div>
    </template>

    <div class="stack wishes">
      <h3 class="subhead">报告里放哪些 AI 写的内容</h3>
      <el-checkbox v-model="content.show_page_words" :disabled="frozen">页面上的标题、经过、小传，以及词和梗的锐评</el-checkbox>
      <el-checkbox v-model="content.show_awards" :disabled="frozen">颁奖</el-checkbox>
      <el-checkbox v-model="content.show_theatre" :disabled="frozen">小剧场</el-checkbox>
      <el-checkbox v-if="old.length" v-model="content.show_interpretation" :disabled="frozen">
        旧版本放进来的 {{ old.length }} 段文案
      </el-checkbox>
      <div v-if="!frozen && content.show_page_words && quips.missing.value.length" class="cluster">
        <span>有 {{ quips.missing.value.length }} 个词和梗还没有锐评，报告里先空着。</span>
        <el-button :loading="quips.writing.value" @click="quips.write()">让 AI 补写</el-button>
      </div>
      <p class="note">在其他页面改过的内容，这里会一起变。取消勾选的部分不会写进任何导出文件。</p>
    </div>

    <div v-if="awards.length" class="stack">
      <h3 class="subhead">奖项</h3>
      <div v-for="a in awards" :key="a.section_id" class="stack piece">
        <div class="cluster cluster--between">
          <strong>{{ a.subject_member_key ? member(a.subject_member_key).display_name : "" }}</strong>
          <el-button v-if="!frozen" link type="primary" @click="remove([a.section_id])">拿掉</el-button>
        </div>
        <el-input :model-value="a.title" :disabled="frozen" aria-label="奖名" @update:model-value="edit(a.section_id, { title: $event })" />
        <el-input :model-value="a.text" :disabled="frozen" type="textarea" autosize aria-label="颁奖词" @update:model-value="edit(a.section_id, { text: $event })" />
      </div>
    </div>
    <div v-if="scene" class="stack piece">
      <div class="cluster cluster--between">
        <h3 class="subhead">小剧场：{{ scene.title }}</h3>
        <el-button v-if="!frozen" link type="primary" @click="remove([scene.section_id])">拿掉</el-button>
      </div>
      <p class="note">台词全部虚构，报告里会注明。</p>
      <p v-for="(l, i) in scene.lines ?? []" :key="i"><strong>{{ l.speaker }}</strong> {{ l.text }}</p>
    </div>
    <div v-if="old.length" class="cluster">
      <el-button v-if="!frozen" link type="primary" @click="remove(old.map((s) => s.section_id))">拿掉旧版本的 {{ old.length }} 段文案</el-button>
    </div>
  </section>
</template>

<style scoped>
.panel {
  gap: 26px;
}
.wishes {
  gap: 2px;
}
.wishes .el-checkbox {
  height: auto;
  min-height: 30px;
  white-space: normal;
}
.piece {
  gap: 8px;
}
p {
  margin: 0;
  overflow-wrap: anywhere;
}
</style>
