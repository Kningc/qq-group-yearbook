<script setup lang="ts">
import type { AiSceneSection } from "../contracts/scene";
import AiMark from "./AiMark.vue";

/** A compact list has no heading of its own, so its texts carry the mark. */
withDefaults(defineProps<{ sections: AiSceneSection[]; compact?: boolean }>(), { compact: false });

const KIND_NAMES: Record<string, string> = {
  keyword: "群关键词",
  atmosphere: "氛围变化",
  stage: "阶段回顾",
  chronicle: "大事记",
  meme: "梗的流行与消退",
  role: "群内角色",
  highlight: "名场面",
  closing: "结语",
  microcopy: "短评",
  award: "颁奖典礼",
  theatre: "小剧场",
};
</script>

<template>
  <div class="ai-list" :class="{ 'ai-list--compact': compact }">
    <section
      v-for="(s, i) in sections"
      :key="s.id"
      class="ai-item"
      :data-kind="s.kind"
      :data-tier="s.tier"
    >
      <h4 v-if="!compact && (i === 0 || sections[i - 1].kind !== s.kind)" class="ai-kind">
        {{ KIND_NAMES[s.kind] ?? "文案" }}
      </h4>
      <h3 v-if="s.title" class="ai-title">
        {{ s.title }}<span v-if="s.subject" class="ai-subject">{{ s.subject }}</span>
      </h3>
      <p v-else-if="s.subject && !compact" class="ai-title">{{ s.subject }}</p>
      <p v-if="s.text" class="ai-text">{{ s.text }}<AiMark v-if="compact" /></p>

      <figure v-for="(q, qi) in s.quotes" :key="`q${qi}`" class="ai-quote">
        <blockquote>{{ q.text }}</blockquote>
        <figcaption>原话 · {{ q.sender }}<span v-if="q.tsLabel"> · {{ q.tsLabel }}</span></figcaption>
      </figure>

      <div v-if="s.lines.length" class="ai-lines">
        <p class="ai-fiction">以下台词全部虚构，不是任何人的真实发言</p>
        <p v-for="(line, li) in s.lines" :key="`l${li}`">
          <strong>{{ line.speaker }}</strong>{{ line.text }}
        </p>
      </div>

      <small v-if="!compact && s.evidenceCount" class="ai-proof">
        依据 {{ s.evidenceCount }} 条聊天记录<template v-if="s.evidenceLabels.length">
          （{{ s.evidenceLabels.join("、") }}{{ s.evidenceCount > s.evidenceLabels.length ? " 等" : "" }}）
        </template>
        <template v-if="s.reviewed"> · 有人核对过</template>
        <template v-if="s.edited"> · 有人改过</template>
      </small>
    </section>
  </div>
</template>

<style scoped>
.ai-list {
  display: grid;
  gap: 28px;
}
.ai-list--compact {
  gap: 8px;
}
.ai-item {
  break-inside: avoid;
  min-width: 0;
  overflow-wrap: anywhere;
}
.ai-kind {
  margin: 0 0 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--accent-secondary);
}
.ai-title {
  margin: 0 0 4px;
  font-family: var(--font-heading);
  font-size: 19px;
  line-height: 1.4;
}
.ai-subject {
  margin-left: 10px;
  font-family: var(--font-body);
  font-size: 15px;
  font-weight: 400;
  color: var(--muted);
}
.ai-text {
  margin: 0;
}
.ai-quote,
.ai-lines {
  margin: 12px 0 0;
  padding-left: 14px;
  border-left: 2px solid var(--border);
}
.ai-quote blockquote {
  margin: 0;
}
.ai-quote figcaption,
.ai-proof,
.ai-lines .ai-fiction {
  font-size: 13px;
  color: var(--muted);
}
.ai-proof {
  display: block;
  margin-top: 8px;
}
.ai-lines p {
  margin: 4px 0;
}
.ai-lines strong {
  margin-right: 10px;
  color: var(--accent-secondary);
}
</style>
