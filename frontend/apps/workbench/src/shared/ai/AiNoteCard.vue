<script setup lang="ts">
/** The AI's words about one thing, on the page of that thing, with everything to change them. */
import { computed, reactive, ref, watch } from "vue";
import { AiMark } from "@qq-group-yearbook/recap-renderer";
import { useAiStore } from "../../stores/ai";
import { useWorkbenchStore } from "../../stores/workbench";
import type { AiKind } from "../api/client";
import ModalDialog from "../components/ModalDialog.vue";
import { useAiNotes } from "./useAiNotes";

const props = defineProps<{
  kind: AiKind;
  target: string;
  /** What the button says before anything was written. */
  ask: string;
  /** The page shows the title itself. */
  untitled?: boolean;
  /** Said next to the button, for example what it costs. */
  hint?: string;
}>();

const ai = useAiStore();
const store = useWorkbenchStore();
const notes = useAiNotes(props.kind);
const any = computed(() => notes.any(props.target));
const note = computed(() => notes.note(props.target));
/** MBTI: a reason goes with its letter, so a letter changed by hand has none. */
const letters = computed(() => {
  const axes = (note.value?.data as { axes?: { letter: string; name: string; text: string }[] } | undefined)?.axes ?? [];
  return axes.filter((a, i) => note.value?.title[i] === a.letter);
});
const writing = computed(() => ai.isWriting(props.kind, props.target));
const editing = ref(false);
const draft = reactive({ title: "", text: "", quip: "" });

const write = () =>
  ai.generate({ kind: props.kind, targets: props.kind === "overview" ? [] : [props.target] });
function edit(): void {
  const n = note.value;
  if (!n) return;
  Object.assign(draft, { title: n.title, text: n.text, quip: n.quip });
  editing.value = true;
}
async function save(): Promise<void> {
  if (await notes.change(props.target, { ...draft })) editing.value = false;
}
watch(
  () => props.target,
  () => (editing.value = false),
);
</script>

<template>
  <section class="ai-note" :aria-busy="writing" aria-label="AI 写的内容">
    <template v-if="writing && !note">
      <p class="note" role="status">AI 正在读聊天记录，写好会直接出现在这里。</p>
      <el-skeleton animated :rows="3" />
    </template>
    <template v-else-if="note">
      <h3 v-if="note.title && !untitled" class="title">{{ note.title }}</h3>
      <p v-for="(p, i) in note.text.split(/\n+/).filter(Boolean)" :key="i" class="text">{{ p }}</p>
      <p v-if="note.quip" class="quip">{{ note.quip }}</p>
      <dl v-if="letters.length" class="letters">
        <div v-for="a in letters" :key="a.letter">
          <dt>{{ a.letter }}<small>{{ a.name }}</small></dt>
          <dd>{{ a.text }}</dd>
        </div>
      </dl>
      <ul v-if="note.quotes.length" class="quotes">
        <li v-for="q in note.quotes" :key="q.msg_id + q.text">
          <button type="button" title="看前后文" @click="store.openMessageContext(q.msg_id, 'AI 引用的原话')">
            「{{ q.text }}」<span>{{ q.sender }}，{{ q.time_label.slice(0, 10) }}</span>
          </button>
        </li>
      </ul>
      <div class="cluster tools">
        <AiMark class="mark" /><span v-if="note.edited" class="note">你改过</span>
        <el-button link type="primary" @click="edit">改一改</el-button>
        <el-button link type="primary" :loading="writing" @click="write">换一版</el-button>
        <el-button v-if="note.can_undo" link type="primary" @click="notes.change(target, { undo: true })">换回上一版</el-button>
        <el-button link type="primary" @click="notes.change(target, { hidden: true })">
          {{ untitled ? "恢复原样" : "不要显示" }}
        </el-button>
      </div>
    </template>
    <div v-else class="cluster">
      <el-button v-if="any" @click="notes.change(target, { hidden: false })">显示 AI 写的版本</el-button>
      <el-button v-else :loading="ai.starting" @click="write">{{ ask }}</el-button>
      <span v-if="hint && !any" class="note">{{ hint }}</span>
    </div>

    <!-- Outside of sticky columns, which would cover part of it. -->
    <Teleport v-if="editing" to="body">
      <ModalDialog title="改一改" @close="editing = false">
        <el-form label-position="top" @submit.prevent="save">
          <el-form-item label="标题"><el-input v-model="draft.title" maxlength="200" /></el-form-item>
          <el-form-item label="正文">
            <el-input v-model="draft.text" type="textarea" maxlength="4000" :autosize="{ minRows: 4, maxRows: 14 }" />
          </el-form-item>
          <el-form-item label="一句短评"><el-input v-model="draft.quip" maxlength="300" /></el-form-item>
        </el-form>
        <template #actions>
          <el-button @click="editing = false">取消</el-button>
          <el-button type="primary" @click="save">保存</el-button>
        </template>
      </ModalDialog>
    </Teleport>
  </section>
</template>

<style scoped>
.ai-note {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.title {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
}
.text {
  max-width: 68ch;
  margin: 0;
  font-size: 15px;
  line-height: 1.8;
}
.quip {
  max-width: 68ch;
  margin: 0;
  color: var(--ink-2);
  font-size: 15px;
}
.letters {
  display: grid;
  gap: 8px;
  max-width: 68ch;
  margin: 0;
}
.letters div {
  display: grid;
  grid-template-columns: 4.5em minmax(0, 1fr);
  gap: 8px;
}
.letters dt {
  font-weight: 650;
}
.letters small {
  margin-left: 6px;
  color: var(--ink-3);
  font-size: 12px;
  font-weight: 400;
}
.letters dd {
  margin: 0;
}
.quotes {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.quotes button {
  padding: 2px 0;
  border: 0;
  background: none;
  color: var(--ink);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.quotes button:hover {
  color: var(--accent);
}
.quotes span {
  margin-left: 6px;
  color: var(--ink-3);
  font-size: 13px;
}
.tools {
  gap: 4px 14px;
}
.tools .el-button,
.mark {
  margin: 0;
}
</style>
