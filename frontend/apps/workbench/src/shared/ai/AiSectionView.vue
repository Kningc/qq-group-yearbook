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

const status = computed<{ tone: "success" | "warning" | "danger"; text: string }>(() => {
  const s = props.section;
  if (s.status === "unknown") return { tone: "warning", text: "证据不足，未作判断" };
  if (s.status === "blocked") return { tone: "danger", text: "未通过核验" };
  if (s.review === "rejected") return { tone: "danger", text: "已驳回" };
  if (!s.requires_human_review) return { tone: "success", text: "已通过核验" };
  return s.review === "approved"
    ? { tone: "success", text: "已人工批准" }
    : { tone: "warning", text: "待人工复核" };
});
</script>

<template>
  <article class="section" :data-status="section.status" :data-kind="section.kind">
    <div class="cluster">
      <h3 v-if="show.title || show.subject" class="subhead">
        {{ show.title }}<span v-if="show.subject" class="subject">{{ show.subject }}</span>
      </h3>
      <el-tag :type="status.tone" disable-transitions>{{ status.text }}</el-tag>
      <el-tag v-if="section.evidence_tier === 'ai_creative'" type="info" disable-transitions>AI 创作</el-tag>
      <el-tag v-if="section.edited" type="info" disable-transitions>人工编辑过</el-tag>
    </div>
    <p v-if="section.status !== 'unknown'" class="text">{{ show.text }}</p>
    <blockquote v-for="(q, i) in show.quotes" :key="i">
      {{ q.text }}<cite v-if="q.sender">{{ q.sender }}</cite>
    </blockquote>
    <div v-if="show.lines.length" class="lines">
      <p class="note">以下台词全部虚构</p>
      <p v-for="(line, i) in show.lines" :key="i"><strong>{{ line.speaker }}</strong> {{ line.text }}</p>
    </div>
    <ul v-if="section.issues.length" class="issues">
      <li v-for="(issue, i) in section.issues" :key="i" :data-blocking="issue.blocking">{{ issue.message }}</li>
    </ul>
    <div v-if="section.evidence_ids.length" class="cluster evidence">
      <span class="note">证据</span>
      <el-button
        v-for="(id, i) in section.evidence_ids"
        :key="id"
        link
        type="primary"
        class="evidence__link"
        :title="id"
        @click="store.openMessageContext(id, 'AI 文案的证据')"
      >
        {{ section.evidence_labels[i] ?? id }}
      </el-button>
    </div>
    <slot />
  </article>
</template>

<style scoped>
.section {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.section + .section {
  padding-top: 18px;
  border-top: 1px solid var(--line);
}
.text,
.lines p:not(.note) {
  max-width: 72ch;
  margin: 0;
  font-size: 15px;
  line-height: 1.75;
}
.subject {
  margin-left: 8px;
  color: var(--ink-3);
  font-weight: 400;
}
blockquote {
  margin: 0;
  padding: 8px 14px;
  border-radius: 6px;
  background: var(--fill);
}
cite {
  margin-left: 10px;
  color: var(--ink-3);
  font-style: normal;
}
.lines {
  display: grid;
  gap: 4px;
}
.issues {
  margin: 0;
  padding-left: 18px;
  color: var(--el-color-warning);
}
.issues [data-blocking="true"] {
  color: var(--el-color-danger);
}
.evidence {
  gap: 2px 12px;
}
</style>
