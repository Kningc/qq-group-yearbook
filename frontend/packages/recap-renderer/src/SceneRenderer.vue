<script setup lang="ts">
import { computed, ref, watch } from "vue";
import AiSectionList from "./components/AiSectionList.vue";
import BehaviorLetterCard from "./components/BehaviorLetterCard.vue";
import DailySparkChart from "./components/DailySparkChart.vue";
import HeatmapGrid from "./components/HeatmapGrid.vue";
import StickerWall from "./components/StickerWall.vue";
import type { PersonalSceneBundle, SceneBundle, SceneSeriesPoint } from "./contracts/scene";
import { BUILTIN_THEMES, resolveThemeManifest } from "./themes/manifests";

const props = withDefaults(
  defineProps<{
    bundle: SceneBundle;
    viewMode?: "group" | "personal";
    selectedPersonId?: string | null;
    allowThemeSwitch?: boolean;
    allowViewSwitch?: boolean;
  }>(),
  {
    viewMode: undefined,
    selectedPersonId: undefined,
    allowThemeSwitch: true,
    allowViewSwitch: true,
  },
);

const emit = defineEmits<{
  (e: "update:viewMode", val: "group" | "personal"): void;
  (e: "update:selectedPersonId", val: string | null): void;
  (e: "update:themeId", val: string): void;
}>();

const localView = ref<"group" | "personal">(props.viewMode ?? props.bundle.initialView ?? "group");
const localPersonId = ref<string | null>(
  props.selectedPersonId ??
    props.bundle.initialPersonId ??
    props.bundle.personalBundles?.[0]?.personId ??
    null,
);
const localThemeId = ref<string>(props.bundle.themeId || "yearbook");
const showPinsDrawer = ref(false);

watch(
  () => props.bundle.themeId,
  (next) => {
    if (next) localThemeId.value = next;
  },
);

watch(
  () => props.viewMode,
  (next) => {
    if (next) localView.value = next;
  },
);

watch(
  () => props.selectedPersonId,
  (next) => {
    if (next !== undefined) localPersonId.value = next;
  },
);

watch(
  () => props.bundle.personalBundles,
  (list) => {
    const items = list ?? [];
    if (!items.length) {
      localPersonId.value = null;
      if (localView.value === "personal") localView.value = "group";
    } else if (!localPersonId.value || !items.some((p) => p.personId === localPersonId.value)) {
      localPersonId.value = items[0].personId;
    }
  },
  { immediate: true },
);

const effectiveView = computed(() => props.viewMode ?? localView.value);
const effectiveThemeId = computed(() => localThemeId.value || props.bundle.themeId || "yearbook");
const themeManifest = computed(() => resolveThemeManifest(effectiveThemeId.value));
const personalList = computed<PersonalSceneBundle[]>(() => props.bundle.personalBundles ?? []);
const activePerson = computed<PersonalSceneBundle | null>(() => {
  if (!personalList.value.length) return null;
  const target = props.selectedPersonId ?? localPersonId.value;
  return personalList.value.find((p) => p.personId === target) ?? personalList.value[0];
});

const themeCssVars = computed(() => {
  const t = themeManifest.value.tokens;
  return {
    "--bg": t.bg,
    "--surface": t.surface,
    "--surface-alt": t.surfaceAlt,
    "--ink": t.ink,
    "--muted": t.muted,
    "--border": t.border,
    "--accent": t.accent,
    "--accent-secondary": t.accentSecondary,
    "--accent-soft": t.accentSoft,
    "--badge-bg": t.badgeBg,
    "--badge-text": t.badgeText,
    "--font-heading": t.fontHeading,
    "--font-body": t.fontBody,
  };
});

const displayedCards = computed(() => {
  if (effectiveView.value === "personal" && activePerson.value) {
    return activePerson.value.cards;
  }
  return props.bundle.cards;
});

function setView(v: "group" | "personal"): void {
  localView.value = v;
  emit("update:viewMode", v);
}

function setPerson(pid: string): void {
  localPersonId.value = pid;
  emit("update:selectedPersonId", pid);
}

function setTheme(tid: string): void {
  localThemeId.value = tid;
  emit("update:themeId", tid);
}

function seriesMax(points: SceneSeriesPoint[]): number {
  const peak = points.reduce((acc, p) => Math.max(acc, p.value), 0);
  return peak > 0 ? peak : 1;
}

function tierLabel(tier: string): string {
  if (tier === "recorded_fact") return "记录事实";
  if (tier === "algorithmic_inference") return "算法推测";
  if (tier === "ai_interpretation") return "AI 解读";
  return "AI 创作";
}

/** AI copy never mixes with fact chapters: interpretation and creation get their own zones. */
const narrative = computed(() =>
  effectiveView.value === "group" ? (props.bundle.aiSections ?? []) : [],
);
const interpretation = computed(() => narrative.value.filter((s) => s.tier !== "ai_creative"));
const creative = computed(() => narrative.value.filter((s) => s.tier === "ai_creative"));
const personalAi = computed(() =>
  effectiveView.value === "personal" ? (activePerson.value?.aiSections ?? []) : [],
);
const coverageNote = computed(() => interpretation.value.find((s) => s.coverageNote)?.coverageNote);

const versionPinEntries = computed(() => {
  const pins = props.bundle.versionPins;
  if (!pins || typeof pins !== "object") return [];
  return Object.entries(pins);
});
</script>

<template>
  <section class="recap-scene" :data-theme="effectiveThemeId" :style="themeCssVars">
    <!-- Top interactive toolbar (hidden in print) -->
    <div v-if="allowViewSwitch || allowThemeSwitch" class="recap-toolbar no-print">
      <div v-if="allowViewSwitch" class="toolbar-group" role="tablist" aria-label="回顾视角切换">
        <button
          type="button"
          class="tool-pill"
          :class="{ 'tool-pill--active': effectiveView === 'group' }"
          @click="setView('group')"
        >
          群全局视角
        </button>
        <button
          v-if="personalList.length"
          type="button"
          class="tool-pill"
          :class="{ 'tool-pill--active': effectiveView === 'personal' }"
          @click="setView('personal')"
        >
          成员个人视角 ({{ personalList.length }})
        </button>
        <select
          v-if="effectiveView === 'personal' && personalList.length"
          class="person-select"
          aria-label="选择个人视角成员"
          :value="activePerson?.personId ?? ''"
          @change="setPerson(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="p in personalList" :key="p.personId" :value="p.personId">
            {{ p.displayName }}（#{{ p.rank }} · {{ p.validMessageCount }} 条）
          </option>
        </select>
      </div>

      <div v-if="allowThemeSwitch" class="toolbar-group" aria-label="主题切换">
        <button
          v-for="t in BUILTIN_THEMES"
          :key="t.id"
          type="button"
          class="theme-dot"
          :class="{ 'theme-dot--active': effectiveThemeId === t.id }"
          @click="setTheme(t.id)"
        >
          {{ t.name }}
        </button>
      </div>
    </div>

    <!-- Cover Header -->
    <header class="recap-cover">
      <div class="recap-cover__meta">
        <span class="recap-eyebrow">QQ GROUP YEARBOOK · {{ bundle.periodBadge || "离线群聊回顾" }}</span>
        <span v-if="bundle.frozen" class="recap-badge">已冻结快照</span>
        <span v-else class="recap-badge recap-badge--soft">编辑中预览</span>
        <span v-if="bundle.sourceImportsRemoved" class="recap-badge recap-badge--warn">源导入已移除</span>
        <button
          v-if="versionPinEntries.length"
          type="button"
          class="pins-toggle no-print"
          @click="showPinsDrawer = !showPinsDrawer"
        >
          {{ showPinsDrawer ? "收起 9 项指纹" : "查看 9 项版本指纹" }}
        </button>
      </div>

      <template v-if="effectiveView === 'personal' && activePerson">
        <h1>{{ activePerson.displayName }} · 个人专属回顾</h1>
        <p class="recap-subtitle">
          <span v-if="activePerson.titleSnapshot" class="title-chip">
            头衔快照：{{ activePerson.titleSnapshot }}
          </span>
          <span>{{ bundle.groupTitle }}</span>
        </p>
        <p class="recap-period">{{ activePerson.periodLabel }}</p>
      </template>

      <template v-else>
        <h1>{{ bundle.groupTitle }}</h1>
        <p v-if="bundle.subtitle" class="recap-subtitle">{{ bundle.subtitle }}</p>
        <p class="recap-period">{{ bundle.periodLabel }}</p>
      </template>

      <dl v-if="showPinsDrawer && versionPinEntries.length" class="pins-grid">
        <div v-for="[k, v] in versionPinEntries" :key="k" class="pin-item">
          <dt>{{ k }}</dt>
          <dd>{{ typeof v === "object" ? JSON.stringify(v) : String(v) }}</dd>
        </div>
      </dl>

      <ul v-if="bundle.privacyWarnings && bundle.privacyWarnings.length" class="recap-warnings">
        <li v-for="(warn, idx) in bundle.privacyWarnings" :key="`pw-${idx}`">{{ warn }}</li>
      </ul>
      <ul v-if="bundle.aiReviewFlags && bundle.aiReviewFlags.length" class="recap-warnings recap-warnings--review">
        <li v-for="(flag, idx) in bundle.aiReviewFlags" :key="`af-${idx}`">{{ flag }}</li>
      </ul>
    </header>

    <p v-if="narrative.length" class="zone-legend">
      本报告分三栏：<a href="#zone-facts">记录事实</a>
      <template v-if="interpretation.length">、<a href="#zone-interpretation">AI 解读</a></template>
      <template v-if="creative.length">、<a href="#zone-creative">AI 创作</a></template>
    </p>

    <aside v-if="personalAi.length" class="ai-zone" data-tier="ai_interpretation">
      <header><h2>AI 解读</h2><p>根据本人统计生成，已人工复核，不属于统计事实。</p></header>
      <AiSectionList :sections="personalAi" compact />
    </aside>

    <!-- Scene Chapters -->
    <h2 v-if="narrative.length" id="zone-facts" class="zone-title">记录事实</h2>
    <div class="recap-cards">
      <article
        v-for="(card, cardIdx) in displayedCards"
        :key="card.id"
        class="recap-card"
        :data-availability="card.availability"
        :data-evidence="card.evidenceTier"
      >
        <div class="recap-card__head">
          <div>
            <span class="chapter-num">CHAPTER {{ String(cardIdx + 1).padStart(2, "0") }}</span>
            <h2>{{ card.title }}</h2>
            <p v-if="card.subtitle" class="card-subtitle">{{ card.subtitle }}</p>
          </div>
          <span class="recap-tier">{{ tierLabel(card.evidenceTier) }}</span>
        </div>

        <template v-if="card.availability === 'OK' || card.availability === 'VALID_ZERO'">
          <p class="recap-summary">{{ card.summaryText }}</p>

          <blockquote v-if="card.aiCopy" class="recap-ai-copy">
            <span class="ai-tag">手写短评</span>
            <p>{{ card.aiCopy }}</p>
          </blockquote>

          <div v-if="card.aiSections && card.aiSections.length" class="recap-ai-copy" data-tier="ai_interpretation">
            <span class="ai-tag">AI 解读 · 只依据本卡统计</span>
            <AiSectionList :sections="card.aiSections" compact />
          </div>

          <p v-if="card.note" class="recap-note">编者按：{{ card.note }}</p>

          <div v-if="card.kpis && card.kpis.length" class="recap-kpis">
            <div v-for="kpi in card.kpis" :key="kpi.label" class="recap-kpi">
              <span class="recap-kpi__label">{{ kpi.label }}</span>
              <strong class="recap-kpi__value">{{ kpi.value }}</strong>
            </div>
          </div>

          <HeatmapGrid
            v-if="card.heatmap24x7 && card.heatmap24x7.length"
            :matrix="card.heatmap24x7"
            class="viz-gap"
          />

          <DailySparkChart
            v-if="card.dailySeries && card.dailySeries.length"
            :points="card.dailySeries"
            caption="逐日发言趋势"
            class="viz-gap"
          />

          <DailySparkChart
            v-if="card.trajectory && card.trajectory.weeks.length"
            :points="card.trajectory.weeks"
            :caption="`参与轨迹泳道 · ${card.trajectory.statusZh}（${card.trajectory.firstDate} 至 ${card.trajectory.lastDate}）`"
            class="viz-gap"
          />

          <div v-if="card.segments && card.segments.length" class="seg-strip">
            <div v-for="(s, idx) in card.segments" :key="idx" class="seg-pill">
              <strong>{{ s.labelZh }}</strong>
              <span>{{ s.startDate }} ~ {{ s.endDate }} · 日均 {{ s.avgDaily }}</span>
            </div>
          </div>

          <div v-if="card.series && card.series.length" class="recap-bars" role="img" :aria-label="card.title">
            <div
              v-for="pt in card.series"
              :key="pt.label"
              class="recap-bar-col"
              :title="`${pt.label}: ${pt.value}`"
            >
              <div class="recap-bar-track">
                <div
                  class="recap-bar-fill"
                  :style="{ height: `${Math.max(4, Math.round((pt.value / seriesMax(card.series)) * 100))}%` }"
                />
              </div>
              <span class="recap-bar-label">{{ pt.label.replace("时", "") }}</span>
            </div>
          </div>

          <div v-if="card.risingTerms && card.risingTerms.length" class="rising-strip">
            <span v-for="rt in card.risingTerms" :key="rt.label" class="rising-chip">
              ↗ {{ rt.label }} (+{{ rt.delta.toFixed(1) }})
            </span>
          </div>

          <div v-if="card.repeatChains && card.repeatChains.length" class="chain-list">
            <div v-for="(ch, idx) in card.repeatChains" :key="idx" class="chain-row">
              <strong>「{{ ch.text }}」</strong>
              <span>{{ ch.length }} 连击 · {{ ch.uniqueUsers }} 人接龙</span>
            </div>
          </div>

          <StickerWall v-if="card.stickers && card.stickers.length" :stickers="card.stickers" />

          <BehaviorLetterCard v-if="card.behaviorCard" :card="card.behaviorCard" />

          <div v-if="card.highlights && card.highlights.length" class="hl-list">
            <div v-for="(hl, idx) in card.highlights" :key="idx" class="hl-item">
              <div class="hl-head">
                <span class="hl-badge">{{ hl.badge }}</span>
                <strong>{{ hl.title }}</strong>
              </div>
              <p class="hl-sum">{{ hl.summary }}</p>
              <ul v-if="hl.quotes && hl.quotes.length" class="hl-quotes">
                <li v-for="(q, qIdx) in hl.quotes" :key="qIdx">
                  <strong>{{ q.sender }}</strong>
                  <small v-if="q.tsLabel">{{ q.tsLabel }}</small>
                  <span>{{ q.text }}</span>
                </li>
              </ul>
            </div>
          </div>

          <ol v-if="card.rankings && card.rankings.length" class="recap-rankings">
            <li v-for="(item, idx) in card.rankings" :key="`${item.label}-${idx}`" class="recap-rank-row">
              <span class="recap-rank-num">#{{ item.rank }}</span>
              <span class="recap-rank-label">{{ item.label }}</span>
              <span v-if="item.extra" class="recap-rank-extra">{{ item.extra }}</span>
              <strong class="recap-rank-val">{{ item.value.toLocaleString() }}</strong>
            </li>
          </ol>

          <p v-if="card.disclaimer" class="recap-disclaimer">{{ card.disclaimer }}</p>
        </template>

        <p v-else class="recap-unavailable">状态：{{ card.availability }}</p>
      </article>
    </div>

    <section
      v-if="interpretation.length"
      id="zone-interpretation"
      class="ai-zone"
      data-tier="ai_interpretation"
    >
      <header>
        <h2>AI 解读</h2>
        <p>
          由模型根据聊天片段写成，可能有误读；数字来自本地统计。<template v-if="coverageNote">
            {{ coverageNote }}。
          </template>
        </p>
      </header>
      <AiSectionList :sections="interpretation" />
    </section>

    <section v-if="creative.length" id="zone-creative" class="ai-zone" data-tier="ai_creative">
      <header>
        <h2>AI 创作</h2>
        <p>颁奖与小剧场只为好玩，不是事实记录。</p>
      </header>
      <AiSectionList :sections="creative" />
    </section>

    <footer v-if="effectiveView === 'personal' && activePerson" class="recap-footer">
      <p>{{ activePerson.epilogue }}</p>
      <small>QQ Group Yearbook · 离线本地生成 · 零外网依赖</small>
    </footer>
    <footer v-else class="recap-footer">
      <small>QQ Group Yearbook · {{ themeManifest.name }}主题 · 离线本地生成 · 零外网依赖</small>
    </footer>
  </section>
</template>

<style scoped>
.recap-scene {
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-body);
  padding: 28px;
  border-radius: 18px;
  line-height: 1.65;
  border: 1px solid var(--border);
}

.recap-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 16px;
  margin-bottom: 18px;
  border-bottom: 1px dashed var(--border);
}
.toolbar-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.tool-pill,
.theme-dot,
.pins-toggle {
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--ink);
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.tool-pill--active,
.theme-dot--active {
  background: var(--accent);
  color: #ffffff;
  border-color: var(--accent);
}
.person-select {
  height: 30px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--ink);
  font-size: 12px;
}

.recap-cover {
  border-bottom: 2px solid var(--border);
  padding-bottom: 20px;
  margin-bottom: 24px;
}
.recap-cover__meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.recap-eyebrow {
  font-size: 11px;
  letter-spacing: 0.14em;
  font-weight: 700;
  color: var(--accent);
}
.recap-badge {
  background: var(--accent-soft);
  color: var(--accent);
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
}
.recap-badge--soft {
  background: var(--surface-alt);
  color: var(--muted);
}
.recap-badge--warn {
  background: var(--badge-bg);
  color: var(--badge-text);
}
.recap-cover h1 {
  margin: 0;
  font-size: 28px;
  line-height: 1.25;
  font-family: var(--font-heading);
}
.recap-subtitle {
  margin: 6px 0 0;
  font-size: 15px;
  color: var(--ink);
  opacity: 0.88;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.title-chip {
  font-size: 12px;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--badge-bg);
  color: var(--badge-text);
  font-weight: 600;
}
.recap-period {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 13px;
}

.pins-grid {
  margin: 12px 0 0;
  padding: 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px;
  font-size: 11px;
}
.pin-item dt {
  color: var(--muted);
  font-weight: 600;
}
.pin-item dd {
  margin: 2px 0 0;
  word-break: break-all;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.recap-warnings {
  margin: 12px 0 0;
  padding: 9px 14px;
  background: var(--badge-bg);
  border: 1px solid var(--border);
  border-radius: 10px;
  color: var(--badge-text);
  font-size: 12px;
  list-style: none;
  display: grid;
  gap: 4px;
}

.recap-cards {
  display: grid;
  gap: 20px;
}
.recap-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 22px;
  break-inside: avoid;
}
.recap-card__head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 10px;
}
.chapter-num {
  display: block;
  font-size: 10px;
  letter-spacing: 0.14em;
  color: var(--accent-secondary);
  font-weight: 700;
}
.recap-card__head h2 {
  margin: 2px 0 0;
  font-size: 20px;
  font-family: var(--font-heading);
}
.card-subtitle {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--muted);
}
.recap-tier {
  font-size: 11px;
  color: var(--muted);
  border: 1px solid var(--border);
  padding: 2px 9px;
  border-radius: 999px;
  white-space: nowrap;
}
.recap-summary {
  margin: 0 0 14px;
  font-size: 14px;
}
.recap-ai-copy {
  margin: 0 0 14px;
  padding: 10px 14px;
  border-left: 3px solid var(--accent-secondary);
  background: var(--surface-alt);
  border-radius: 0 10px 10px 0;
}
.recap-ai-copy p {
  margin: 4px 0 0;
  font-size: 13px;
}
.ai-tag {
  font-size: 10px;
  font-weight: 700;
  color: var(--accent-secondary);
  letter-spacing: 0.08em;
}
.zone-legend {
  margin: 0 0 18px;
  font-size: 13px;
  color: var(--muted);
}
.zone-legend a {
  color: var(--accent);
}
.zone-title {
  margin: 0 0 14px;
  font-size: 20px;
  font-family: var(--font-heading);
}
.ai-zone {
  margin: 24px 0;
  padding: 22px;
  border-radius: 16px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.ai-zone[data-tier="ai_creative"] {
  background: transparent;
  border: 2px dashed var(--accent-secondary);
}
.ai-zone header {
  margin-bottom: 16px;
}
.ai-zone h2 {
  margin: 0;
  font-size: 20px;
  font-family: var(--font-heading);
}
.ai-zone header p {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--muted);
}
.recap-note {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--muted);
  font-style: italic;
}

.recap-kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.recap-kpi {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
}
.recap-kpi__label {
  display: block;
  font-size: 11px;
  color: var(--muted);
}
.recap-kpi__value {
  font-size: 18px;
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}

.viz-gap {
  margin-bottom: 14px;
}
.seg-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}
.seg-pill {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 6px 10px;
  font-size: 12px;
  display: flex;
  gap: 8px;
  align-items: center;
}
.seg-pill strong {
  color: var(--accent);
}
.seg-pill span {
  color: var(--muted);
  font-size: 11px;
}

.recap-bars {
  display: flex;
  align-items: flex-end;
  gap: 4px;
  height: 112px;
  padding: 10px 6px 4px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  margin-bottom: 14px;
}
.recap-bar-col {
  flex: 1;
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  align-items: center;
  gap: 4px;
}
/* Holds the bar apart from its label, which would otherwise squash the tallest bars. */
.recap-bar-track {
  flex: 1;
  min-height: 0;
  width: 100%;
  display: flex;
  align-items: flex-end;
}
.recap-bar-fill {
  width: 100%;
  background: var(--accent);
  border-radius: 4px 4px 0 0;
  opacity: 0.88;
}
.recap-bar-label {
  font-size: 10px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.rising-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.rising-chip {
  font-size: 12px;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.chain-list {
  display: grid;
  gap: 6px;
  margin-bottom: 14px;
}
.chain-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--surface-alt);
  font-size: 13px;
}
.chain-row span {
  font-size: 12px;
  color: var(--muted);
}

.hl-list {
  display: grid;
  gap: 12px;
  margin-bottom: 12px;
}
.hl-item {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px 14px;
}
.hl-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}
.hl-badge {
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--badge-bg);
  color: var(--badge-text);
  font-weight: 700;
}
.hl-sum {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
}
.hl-quotes {
  margin: 8px 0 0;
  padding: 8px 0 0;
  border-top: 1px dashed var(--border);
  list-style: none;
  display: grid;
  gap: 6px;
  font-size: 12px;
}
.hl-quotes li {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.hl-quotes small {
  color: var(--muted);
}

.recap-rankings {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 6px;
}
.recap-rank-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: var(--surface-alt);
  border-radius: 8px;
  font-size: 13px;
}
.recap-rank-num {
  font-weight: 700;
  color: var(--accent);
  width: 28px;
  font-variant-numeric: tabular-nums;
}
.recap-rank-label {
  font-weight: 600;
  flex: 1;
}
.recap-rank-extra {
  color: var(--muted);
  font-size: 12px;
}
.recap-rank-val {
  font-variant-numeric: tabular-nums;
}

.recap-disclaimer {
  margin: 12px 0 0;
  font-size: 12px;
  color: var(--muted);
}
.recap-unavailable {
  color: var(--muted);
  font-size: 13px;
}
.recap-footer {
  margin-top: 24px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  text-align: center;
  color: var(--muted);
  font-size: 12px;
}

@media print {
  .no-print {
    display: none !important;
  }
  .recap-scene {
    border: none;
    padding: 0;
  }
}
</style>
