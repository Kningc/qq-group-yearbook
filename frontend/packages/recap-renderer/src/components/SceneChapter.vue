<script setup lang="ts">
import { computed } from "vue";
import type { SceneCard } from "../contracts/scene";
import { crossesYears, dayText, listStyle } from "../text";
import AiSectionList from "./AiSectionList.vue";
import BarChart from "./BarChart.vue";
import BehaviorLetterCard from "./BehaviorLetterCard.vue";
import DailySparkChart from "./DailySparkChart.vue";
import HeatmapGrid from "./HeatmapGrid.vue";
import RankList from "./RankList.vue";
import StoryText from "./StoryText.vue";
import StickerWall from "./StickerWall.vue";
import WordFlow from "./WordFlow.vue";

const props = defineProps<{ card: SceneCard }>();

const list = computed(() => listStyle(props.card.id, props.card.picked));
/** Words the AI could explain, for readers who missed the joke. */
const glossary = computed(() =>
  list.value.as === "words" ? (props.card.rankings ?? []).filter((r) => r.note).slice(0, 8) : [],
);
const isClosing = computed(() => props.card.kind === "epilogue");
const guessed = computed(() => props.card.evidenceTier === "algorithmic_inference");
const segmentYears = computed(() => {
  const s = props.card.segments ?? [];
  return crossesYears(s[0]?.startDate, s.at(-1)?.endDate);
});
</script>

<template>
  <article
    :id="`chapter-${card.id}`"
    class="chapter"
    :class="{ 'chapter--closing': isClosing }"
    :data-availability="card.availability"
    :data-evidence="card.evidenceTier"
    tabindex="-1"
  >
    <header>
      <h2>{{ card.title }}</h2>
      <p v-if="card.subtitle">{{ card.subtitle }}</p>
      <p v-if="guessed" class="guess">由程序推测，仅供参考</p>
    </header>

    <div class="body">
      <p v-if="card.summaryText" class="lead">{{ card.summaryText }}</p>

      <blockquote v-if="card.aiCopy" class="aside">
        <p>{{ card.aiCopy }}</p>
      </blockquote>
      <div v-if="card.aiSections?.length" class="aside" data-tier="ai_interpretation">
        <small>AI 写的</small>
        <AiSectionList :sections="card.aiSections" compact />
      </div>
      <p v-if="card.note" class="aside">{{ card.note }}</p>

      <StoryText v-if="card.story" :story="card.story" />

      <dl v-if="card.kpis?.length" class="facts">
        <div v-for="kpi in card.kpis" :key="kpi.label">
          <dt>{{ kpi.label }}</dt>
          <dd>{{ kpi.value }}</dd>
        </div>
      </dl>

      <BarChart
        v-if="card.series?.length"
        :points="card.series"
        :caption="card.kind === 'annual' ? '每个月的消息数' : '一天里的每个小时'"
      />
      <HeatmapGrid v-if="card.heatmap24x7?.length" :matrix="card.heatmap24x7" />
      <DailySparkChart v-if="card.dailySeries?.length" :points="card.dailySeries" />
      <section v-if="(card.segments?.length ?? 0) > 1">
        <h3>这段日子可以分成几段</h3>
        <ol class="lines">
          <li v-for="s in card.segments" :key="s.startDate">
            <strong>{{ s.labelZh }}</strong>
            <span>
              {{ dayText(s.startDate, segmentYears) }}到 {{ dayText(s.endDate, segmentYears) }}，平均每天
              {{ Math.round(s.avgDaily).toLocaleString() }} 条
            </span>
          </li>
        </ol>
      </section>

      <section v-if="card.trajectory?.weeks.length">
        <DailySparkChart :points="card.trajectory.weeks" caption="每周的消息数" weekly />
        <p class="status">{{ card.trajectory.statusZh }}。</p>
      </section>

      <StickerWall v-if="card.stickers?.length" :stickers="card.stickers" />

      <section v-if="card.rankings?.length">
        <h3 v-if="list.heading">{{ list.heading }}</h3>
        <component
          :is="list.as === 'words' ? WordFlow : RankList"
          :items="card.rankings"
          :unit="list.unit"
        />
        <dl v-if="glossary.length" class="glossary">
          <div v-for="g in glossary" :key="g.label"><dt>{{ g.label }}</dt><dd>{{ g.note }}</dd></div>
          <small>解释是 AI 写的</small>
        </dl>
      </section>

      <section v-if="card.risingTerms?.length">
        <h3>最近越聊越多的词</h3>
        <p class="terms">{{ card.risingTerms.map((t) => t.label).join("、") }}</p>
      </section>

      <section v-if="card.repeatChains?.length">
        <h3>{{ card.picked?.includes("chains") ? "难忘的几回接龙" : "接得最长的几回" }}</h3>
        <ol class="lines">
          <li v-for="(ch, idx) in card.repeatChains" :key="idx">
            <strong>{{ ch.text }}</strong>
            <span>{{ ch.uniqueUsers }} 个人接了 {{ ch.length }} 条</span>
          </li>
        </ol>
      </section>

      <BehaviorLetterCard v-if="card.behaviorCard" :card="card.behaviorCard" />

      <ul v-if="card.highlights?.length" class="moments">
        <li v-for="(hl, idx) in card.highlights" :key="idx">
          <small>{{ hl.badge }}{{ hl.ai ? "，AI 整理" : "" }}</small>
          <h3>{{ hl.title }}</h3>
          <p v-if="hl.text" class="moments__text">{{ hl.text }}</p>
          <p v-if="hl.quip" class="moments__quip">{{ hl.quip }}</p>
          <p>{{ hl.summary }}</p>
          <figure v-for="(q, qi) in hl.quotes ?? []" :key="qi">
            <blockquote>{{ q.text }}</blockquote>
            <figcaption>{{ q.sender }}<span v-if="q.tsLabel"> · {{ q.tsLabel }}</span></figcaption>
          </figure>
        </li>
      </ul>

      <p v-if="card.disclaimer" class="fine">{{ card.disclaimer }}</p>
    </div>
  </article>
</template>

<style scoped>
.chapter {
  outline: none;
}
.chapter header {
  margin-bottom: 18px;
  break-after: avoid;
}
.chapter h2 {
  margin: 0;
  font-family: var(--font-heading);
  font-size: 26px;
  line-height: 1.3;
  text-wrap: balance;
}
.chapter header p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 15px;
}
.chapter header .guess {
  font-size: 13px;
}
.body {
  display: grid;
  gap: 28px;
  min-width: 0;
}
.body > * {
  min-width: 0;
}
.body :deep(h3) {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.body section > h3 {
  margin-bottom: 14px;
}
.lead,
.terms {
  margin: 0;
  font-size: 18px;
  overflow-wrap: anywhere;
}
.aside {
  margin: 0;
  padding-left: 16px;
  border-left: 3px solid var(--accent-secondary);
}
.aside p {
  margin: 2px 0 0;
}
.aside small,
.moments small {
  color: var(--accent-secondary);
  font-size: 13px;
}
.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(118px, 1fr));
  gap: 18px 24px;
  margin: 0;
}
.facts div {
  display: flex;
  flex-direction: column-reverse;
  justify-content: flex-end;
}
.facts dt {
  color: var(--muted);
  font-size: 14px;
}
.facts dd {
  margin: 0;
  font-family: var(--font-heading);
  font-size: 28px;
  font-weight: 700;
  line-height: 1.3;
}
.lines {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.lines li {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0 16px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}
.lines li:last-child {
  border-bottom: 0;
}
.lines span {
  color: var(--muted);
}
.moments {
  display: grid;
  gap: 24px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.moments li {
  break-inside: avoid;
  overflow-wrap: anywhere;
}
.moments h3 {
  font-family: var(--font-heading);
  font-size: 19px;
}
.moments p {
  margin: 0;
  color: var(--muted);
}
.moments .moments__text {
  margin: 4px 0 6px;
  color: inherit;
}
.moments .moments__quip {
  margin-bottom: 6px;
  color: var(--accent-secondary);
}
.glossary {
  display: grid;
  gap: 6px;
  margin: 18px 0 0;
}
.glossary div {
  display: flex;
  flex-wrap: wrap;
  gap: 0 12px;
}
.glossary dt {
  font-weight: 600;
}
.glossary dd {
  margin: 0;
}
.glossary small {
  color: var(--muted);
  font-size: 13px;
}
.moments figure {
  margin: 12px 0 0;
}
.moments blockquote {
  margin: 0;
  padding-left: 14px;
  border-left: 2px solid var(--border);
}
.moments figcaption {
  padding-left: 16px;
  color: var(--muted);
  font-size: 13px;
}
.status {
  margin: 8px 0 0;
}
.fine {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}
.body :deep(.chart) {
  margin: 0;
  break-inside: avoid;
}
.body :deep(.chart figcaption) {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0 16px;
  margin-bottom: 10px;
}
.body :deep(.chart figcaption span) {
  color: var(--muted);
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}
.chapter--closing .lead {
  font-family: var(--font-heading);
  font-size: 22px;
  white-space: pre-line;
}
</style>
