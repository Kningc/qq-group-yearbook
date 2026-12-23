<script setup lang="ts">
import type { MbtiData } from "../contracts/scene";
import AiMark from "./AiMark.vue";

defineProps<{ mbti: MbtiData }>();
</script>

<template>
  <div class="mbti">
    <p class="code">{{ mbti.code }}<AiMark /></p>
    <p v-if="mbti.text" class="told">{{ mbti.text }}</p>
    <p v-if="mbti.quip" class="quip">{{ mbti.quip }}</p>
    <dl v-if="mbti.axes.length">
      <div v-for="a in mbti.axes" :key="a.letter">
        <dt>{{ a.letter }}<small>{{ a.name }}</small></dt>
        <dd>{{ a.text }}</dd>
      </div>
    </dl>
    <p class="fine">{{ mbti.disclaimer }}</p>
  </div>
</template>

<style scoped>
.mbti {
  display: grid;
  gap: 10px;
  overflow-wrap: anywhere;
}
p,
dl,
dd {
  margin: 0;
}
.code {
  color: var(--accent);
  font-family: var(--font-heading);
  font-size: 48px;
  font-weight: 700;
  letter-spacing: 0.12em;
  line-height: 1.1;
}
.code :deep(.ai-mark) {
  vertical-align: middle;
}
.quip {
  color: var(--accent-secondary);
}
dl {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 18px 32px;
  margin-top: 12px;
}
dl div {
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr);
  gap: 12px;
  break-inside: avoid;
}
dt {
  color: var(--accent);
  font-family: var(--font-heading);
  font-size: 28px;
  font-weight: 700;
  line-height: 1.1;
}
dt small {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  font-family: var(--font-body);
  font-size: 12px;
  font-weight: 400;
}
.fine {
  margin-top: 8px;
  color: var(--muted);
  font-size: 13px;
}
</style>
