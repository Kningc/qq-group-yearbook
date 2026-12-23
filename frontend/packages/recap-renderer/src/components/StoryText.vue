<script setup lang="ts">
import { computed } from "vue";
import type { SceneStory } from "../contracts/scene";
import AiMark from "./AiMark.vue";

const props = defineProps<{ story: SceneStory }>();
const paragraphs = computed(() => props.story.text.split(/\n+/).filter(Boolean));
</script>

<template>
  <section class="story">
    <h3 v-if="story.title">{{ story.title }}<AiMark /></h3>
    <p v-for="(p, i) in paragraphs" :key="i">{{ p }}<AiMark v-if="!story.title && i === 0" /></p>
    <p v-if="story.quip" class="quip">{{ story.quip }}</p>
    <figure v-for="(q, i) in story.quotes" :key="`q${i}`">
      <blockquote>{{ q.text }}</blockquote>
      <figcaption>{{ q.sender }}<span v-if="q.tsLabel"> · {{ q.tsLabel.slice(0, 10) }}</span></figcaption>
    </figure>
  </section>
</template>

<style scoped>
.story {
  display: grid;
  gap: 10px;
  overflow-wrap: anywhere;
}
h3 {
  margin: 0;
  font-family: var(--font-heading);
  font-size: 21px;
  line-height: 1.4;
}
p {
  margin: 0;
}
.quip {
  color: var(--accent-secondary);
}
figure {
  margin: 0;
  padding-left: 14px;
  border-left: 2px solid var(--border);
}
blockquote {
  margin: 0;
}
figcaption {
  color: var(--muted);
  font-size: 13px;
}
</style>
