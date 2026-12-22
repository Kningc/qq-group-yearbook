<script setup lang="ts">
import { computed } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import type { AiSectionDto } from "../api/client";

interface Display {
  title: string;
  text: string;
  subject: string | null;
  quotes: { sender: string; text: string }[];
  lines: { speaker: string; text: string }[];
}

/** Readable form of one section with its status and links back to the original messages. */
const props = defineProps<{ section: AiSectionDto }>();
const store = useWorkbenchStore();
const show = computed(() => props.section.display as unknown as Display);

const status = computed<{ tone: string; text: string }>(() => {
  const s = props.section;
  if (s.status === "unknown") return { tone: "warn", text: "证据不足，未作判断" };
  if (s.status === "blocked") return { tone: "bad", text: "未通过核验" };
  if (s.review === "rejected") return { tone: "bad", text: "已驳回" };
  if (!s.requires_human_review) return { tone: "ok", text: "已通过核验" };
  return s.review === "approved"
    ? { tone: "ok", text: "已人工批准" }
    : { tone: "warn", text: "待人工复核" };
});
</script>

<template>
  <article class="section" :data-status="section.status" :data-kind="section.kind">
    <div class="row">
      <h4 v-if="show.title || show.subject">
        {{ show.title }}<span v-if="show.subject" class="subject">{{ show.subject }}</span>
      </h4>
      <span class="tag" :data-tone="status.tone">{{ status.text }}</span>
      <span v-if="section.evidence_tier === 'ai_creative'" class="tag">AI 创作</span>
      <span v-if="section.edited" class="tag">人工编辑过</span>
      <slot name="actions" />
    </div>
    <p v-if="section.status !== 'unknown'" class="text">{{ show.text }}</p>
    <blockquote v-for="(q, i) in show.quotes" :key="i">
      {{ q.text }}<cite v-if="q.sender">{{ q.sender }}</cite>
    </blockquote>
    <div v-if="show.lines.length" class="lines">
      <p class="hint">以下台词全部虚构</p>
      <p v-for="(line, i) in show.lines" :key="i"><strong>{{ line.speaker }}</strong> {{ line.text }}</p>
    </div>
    <ul v-if="section.issues.length" class="issues">
      <li v-for="(issue, i) in section.issues" :key="i" :data-blocking="issue.blocking">
        {{ issue.message }}
      </li>
    </ul>
    <div v-if="section.evidence_ids.length" class="row evidence">
      <span class="hint">证据</span>
      <button
        v-for="(id, i) in section.evidence_ids"
        :key="id"
        type="button"
        class="link"
        :title="id"
        @click="store.openMessageContext(id, 'AI 文案的证据')"
      >
        {{ section.evidence_labels[i] ?? id }}
      </button>
    </div>
    <slot />
  </article>
</template>

<style scoped src="./ai.css"></style>
<style scoped>
.section {
  display: grid;
  gap: 8px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.text,
.lines p {
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
}
.subject {
  margin-left: 8px;
  font-weight: 400;
  color: #64748b;
}
blockquote {
  margin: 0;
  padding: 6px 12px;
  background: #f1f5f9;
  border-radius: 6px;
  font-size: 13px;
}
cite {
  margin-left: 10px;
  font-style: normal;
  color: #64748b;
}
.lines {
  display: grid;
  gap: 4px;
}
.issues {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  color: #92400e;
}
.issues [data-blocking="true"] {
  color: #b91c1c;
}
.evidence {
  gap: 4px 8px;
}
.link {
  min-height: 26px;
  padding: 2px 8px;
  border: 0;
  background: transparent;
  color: #0f766e;
  text-decoration: underline;
}
</style>
