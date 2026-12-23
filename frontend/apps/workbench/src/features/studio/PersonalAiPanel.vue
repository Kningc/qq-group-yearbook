<script setup lang="ts">
/** The AI on personal pages: portrait, choices, and comments for one member or for everybody. */
import { ElMessage } from "element-plus";
import { computed, reactive, ref, watch } from "vue";
import {
  api,
  type AiJobResponse,
  type PlanAiContentDto,
  type RecapPersonalConfigDto,
  type RecapPlanDto,
  type StudioMemberOptionDto,
} from "../../shared/api/client";
import AiNoteCard from "../../shared/ai/AiNoteCard.vue";
import { tokenText } from "../../shared/ai/labels";
import { useAiNotes } from "../../shared/ai/useAiNotes";
import { errorText } from "../../shared/labels";
import { useAiStore } from "../../stores/ai";
import { useWorkbenchStore } from "../../stores/workbench";
import { withPersonalPicks, withPersonalWords, type PersonalWords } from "./blockConfig";
import type { DraftSaveResult } from "./usePlanEditor";

interface Proposal {
  picks: Record<string, string[]>;
  quips: Record<string, string>;
  remarks: Record<string, string>;
  epilogue: string;
}

const props = defineProps<{
  plan: RecapPlanDto;
  /** The member whose page is open; everything here is about them unless it says "everybody". */
  member: StudioMemberOptionDto;
  members: StudioMemberOptionDto[];
  frozen: boolean;
  ensureSaved: () => Promise<DraftSaveResult>;
}>();
const personal = defineModel<RecapPersonalConfigDto>("personal", { required: true });
const content = defineModel<PlanAiContentDto>("content", { required: true });

/** Fewer messages say too little about a person; the server draws the same line. */
const READ_FROM = 30;
/** The most the server takes in one go. */
const MOST = 80;
const TOKENS_EACH = 7_000;

const ai = useAiStore();
const store = useWorkbenchStore();
const portraits = useAiNotes("member");
const mbti = useAiNotes("mbti");
const wish = reactive({ portrait: true, mbti: true, picks: true, words: true });
/** The choices and words before the last run went in. */
const before = ref<RecapPersonalConfigDto | null>(null);
const summary = ref("");

const target = (memberKey: string) => `${props.plan.plan_id}|${memberKey}`;
const readable = computed(() => props.plan.dataset_id === store.activeDatasetId);
const busy = computed(() => ai.starting || ai.isWriting("page") || ai.isWriting("member") || ai.isWriting("mbti"));
const mine = computed<PersonalWords>(() => personal.value.words?.[props.member.member_key] ?? {});
const remarks = computed(() => Object.entries(mine.value.remarks ?? {}));
const others = computed(() =>
  props.members.filter((m) => !personal.value.words?.[m.member_key]).slice(0, MOST),
);

async function write(members: StudioMemberOptionDto[]): Promise<void> {
  // The request is built from the stored draft, so it must be what is on screen.
  if ((await props.ensureSaved()) !== "saved") return;
  // The page is written with the portrait and the letters at hand, so they come first.
  const first = [
    { kind: "member" as const, wanted: wish.portrait, notes: portraits },
    { kind: "mbti" as const, wanted: wish.mbti, notes: mbti },
  ]
    .filter((s) => s.wanted)
    .map(({ kind, notes }) => ({
      kind,
      targets: members
        .filter((m) => m.valid_message_count >= READ_FROM && !notes.any(m.member_key))
        .map((m) => m.member_key),
    }))
    .filter((s) => s.targets.length);
  const next = async (step: number): Promise<void> => {
    if (step === first.length) return writePages(members);
    let gone = false;
    await ai.generate(first[step], () => {
      if (!gone) void next(step + 1);
      gone = true;
    });
  };
  await next(0);
}

async function writePages(members: StudioMemberOptionDto[]): Promise<void> {
  if (!wish.picks && !wish.words) return;
  const taken = new Set<string>();
  const wanted = { ...wish };
  await ai.generate({ kind: "page", targets: members.map((m) => target(m.member_key)) }, (job) =>
    void take(job, taken, wanted),
  );
}

const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

/** Put every finished page into the draft, once. */
async function take(job: AiJobResponse, taken: Set<string>, wanted: typeof wish): Promise<void> {
  const planId = props.plan.plan_id;
  const fresh = job.batches
    .filter((b) => b.status === "succeeded" && b.target.startsWith(`${planId}|`) && !taken.has(b.target))
    .map((b) => b.target);
  if (!fresh.length || !props.plan.dataset_id) return;
  try {
    const notes = await api.listAiNotes(props.plan.dataset_id);
    if (props.plan.plan_id !== planId) return;
    if (!taken.size) before.value = copy(personal.value);
    let next = personal.value;
    for (const n of notes) {
      if (n.kind !== "page" || !fresh.includes(n.target_id)) continue;
      const memberKey = n.target_id.slice(planId.length + 1);
      const p = n.data as unknown as Proposal;
      if (wanted.picks) for (const [block, keys] of Object.entries(p.picks)) next = withPersonalPicks(next, memberKey, block, keys);
      if (wanted.words) next = withPersonalWords(next, memberKey, { quips: p.quips, remarks: p.remarks, epilogue: p.epilogue });
      taken.add(n.target_id);
    }
    personal.value = next;
    summary.value = `编好了 ${taken.size} 个人的个人页，已放进草稿，可以在“章节”里接着改。`;
  } catch (err) {
    ElMessage.error(errorText(err));
  }
}
function undo(): void {
  if (!before.value) return;
  personal.value = before.value;
  before.value = null;
  summary.value = "";
}
const change = (words: PersonalWords) => {
  personal.value = withPersonalWords(personal.value, props.member.member_key, words);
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
  <section class="stack panel" data-testid="personal-ai">
    <div v-if="!frozen" class="stack">
      <h3 class="subhead">让 AI 帮你编个人页</h3>
      <div class="stack wishes">
        <el-checkbox v-model="wish.portrait">写一段小传（已经有的不重写）</el-checkbox>
        <el-checkbox v-model="wish.mbti">测一个群聊 MBTI（测过的不重测）</el-checkbox>
        <el-checkbox v-model="wish.picks">挑最能认出这个人的词和表情</el-checkbox>
        <el-checkbox v-model="wish.words">给每章写短评，给常说的词写锐评，再写结语</el-checkbox>
      </div>
      <div class="cluster">
        <el-button
          type="primary"
          :loading="busy"
          :disabled="!readable || (!wish.portrait && !wish.mbti && !wish.picks && !wish.words)"
          @click="write([member])"
        >
          {{ busy ? "正在编" : `编${member.display_name}的` }}
        </el-button>
        <el-button v-if="others.length > 1" :disabled="busy || !readable || (!wish.picks && !wish.words)" @click="write(others)">
          还没编的 {{ others.length }} 个人都编（约 {{ tokenText(others.length * TOKENS_EACH) }}）
        </el-button>
        <el-button v-if="before" @click="undo">撤销这次改动</el-button>
      </div>
      <p v-if="summary" role="status">{{ summary }}</p>
      <p v-else-if="!readable" class="note">这份报告用的是另一个数据集，先在左上角切换过去。</p>
      <p v-else class="note">会发送这个人说过的一些原话，名字换成代号。每人约 {{ tokenText(TOKENS_EACH) }}，写小传和测 MBTI 另算。</p>
    </div>

    <div v-if="readable && !frozen" class="stack">
      <h3 class="subhead">{{ member.display_name }}的小传</h3>
      <AiNoteCard
        v-if="portraits.any(member.member_key) || member.valid_message_count >= READ_FROM"
        kind="member"
        :target="member.member_key"
        ask="只写小传"
      />
      <p v-else class="note">说过的话不到 {{ READ_FROM }} 条，写不出小传，也测不出 MBTI。</p>
    </div>
    <div v-if="readable && !frozen && (mbti.any(member.member_key) || member.valid_message_count >= READ_FROM)" class="stack">
      <h3 class="subhead">{{ member.display_name }}的群聊 MBTI</h3>
      <AiNoteCard kind="mbti" :target="member.member_key" ask="只测 MBTI" />
    </div>

    <div v-if="remarks.length" class="stack">
      <h3 class="subhead">词的锐评</h3>
      <label v-for="[term, text] in remarks" :key="term" class="labelled">
        {{ term }}
        <el-input
          :model-value="text"
          :disabled="frozen"
          maxlength="300"
          clearable
          :aria-label="`“${term}”的锐评`"
          @change="change({ remarks: { ...mine.remarks, [term]: $event } })"
        />
      </label>
      <p class="note">清空一条，报告里就不放。没有挑中的词不会出现。</p>
    </div>

    <div class="stack wishes">
      <h3 class="subhead">个人页里放哪些 AI 写的内容</h3>
      <el-checkbox v-model="content.show_page_words" :disabled="frozen">小传和 MBTI</el-checkbox>
      <el-checkbox v-model="content.show_awards" :disabled="frozen">在群报告里得的奖</el-checkbox>
      <p class="note">这两个开关和群报告共用。</p>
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
.subhead {
  margin: 0;
  font-size: 15px;
}
</style>
