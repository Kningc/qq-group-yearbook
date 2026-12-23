<script setup lang="ts">
import { computed, ref, watch } from "vue";
import AiMark from "./components/AiMark.vue";
import AiSectionList from "./components/AiSectionList.vue";
import ReportColophon from "./components/ReportColophon.vue";
import StoryText from "./components/StoryText.vue";
import SceneChapter from "./components/SceneChapter.vue";
import type { PersonalSceneBundle, SceneBundle } from "./contracts/scene";
import { isShown, missingText } from "./text";
import { BUILTIN_THEMES, resolveThemeManifest } from "./themes/manifests";

const props = withDefaults(
  defineProps<{
    bundle: SceneBundle;
    viewMode?: "group" | "personal";
    selectedPersonId?: string | null;
    allowThemeSwitch?: boolean;
    allowViewSwitch?: boolean;
    /** Exported files hide the notes that only help whoever is editing the report. */
    forReaders?: boolean;
  }>(),
  {
    viewMode: undefined,
    selectedPersonId: undefined,
    allowThemeSwitch: true,
    allowViewSwitch: true,
    forReaders: false,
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
const root = ref<HTMLElement | null>(null);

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
    "--on-accent": t.isDark ? t.bg : "#ffffff",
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

/** Awards and the scene stand apart from the chapters, and so does copy of older versions. */
const narrative = computed(() =>
  effectiveView.value === "group" ? (props.bundle.aiSections ?? []) : (activePerson.value?.aiSections ?? []),
);
const readings = computed(() => narrative.value.filter((s) => s.tier !== "ai_creative"));
/** On a personal page they stand at the top instead, next to the portrait. */
const interpretation = computed(() => (effectiveView.value === "group" ? readings.value : []));
const creative = computed(() => narrative.value.filter((s) => s.tier === "ai_creative"));
const personalAi = computed(() => (effectiveView.value === "personal" ? readings.value : []));
const intro = computed(() => (effectiveView.value === "personal" ? activePerson.value?.intro : null) ?? null);
/** The notes explain the mark once, if it appears anywhere. */
const hasAiWords = computed(
  () =>
    Boolean(intro.value || narrative.value.length) ||
    displayedCards.value.some(
      (c) => c.story || c.mbti || c.aiSections?.length || c.highlights?.some((h) => h.ai) || c.rankings?.some((r) => r.note),
    ),
);

/** A closing chapter left in last place follows the AI zones, so the report still ends with it. */
const closing = computed(() => {
  const last = displayedCards.value.at(-1);
  return last?.kind === "epilogue" && isShown(last) ? last : null;
});
const chapters = computed(() => displayedCards.value.filter((c) => isShown(c) && c !== closing.value));
const leftOut = computed(() => displayedCards.value.filter((c) => !isShown(c)));

const contents = computed(() => [
  ...chapters.value.map((c) => ({ id: `chapter-${c.id}`, title: c.title, ai: false })),
  ...(interpretation.value.length ? [{ id: "zone-interpretation", title: "解读", ai: true }] : []),
  ...(creative.value.length ? [{ id: "zone-creative", title: "创作", ai: true }] : []),
]);

const showContents = computed(() => {
  const wanted = effectiveView.value === "personal" ? props.bundle.showPersonalContents : props.bundle.showContents;
  return wanted !== false && contents.value.length > 2;
});

const badge = computed(() => props.bundle.periodBadge ?? "");
const eyebrow = computed(() => {
  if (effectiveView.value === "personal") return `个人${badge.value || "回顾"}`;
  return badge.value && !props.bundle.groupTitle.includes(badge.value) ? badge.value : "QQ 群年鉴";
});
/** Each part stays on one line where it fits; the separator stays with the part before it. */
const titleParts = computed(() =>
  props.bundle.groupTitle.split(" · ").map((part, i, all) => (i < all.length - 1 ? `${part} ·` : part)),
);
const editorNotes = computed(() =>
  props.forReaders ? [] : [...(props.bundle.privacyWarnings ?? []), ...(props.bundle.aiReviewFlags ?? [])],
);

/** Scrolls by script: a `#` link would change the route when the workbench shows the preview. */
function goTo(id: string): void {
  const target = root.value?.querySelector<HTMLElement>(`[id="${id}"]`);
  target?.scrollIntoView({ block: "start" });
  target?.focus({ preventScroll: true });
}
</script>

<template>
  <section
    ref="root"
    class="recap-scene"
    :class="{ 'recap-scene--page': forReaders }"
    :data-theme="effectiveThemeId"
    :style="themeCssVars"
  >
    <div class="sheet">
      <div v-if="allowViewSwitch || allowThemeSwitch" class="recap-toolbar no-print">
        <div v-if="allowViewSwitch && personalList.length" class="tools" role="group" aria-label="看谁的回顾">
          <button
            type="button"
            class="tool-pill"
            :aria-pressed="effectiveView === 'group'"
            @click="setView('group')"
          >
            全群回顾
          </button>
          <button
            type="button"
            class="tool-pill"
            :aria-pressed="effectiveView === 'personal'"
            @click="setView('personal')"
          >
            个人回顾
          </button>
          <select
            v-if="effectiveView === 'personal'"
            class="person-select"
            aria-label="选择群友"
            :value="activePerson?.personId ?? ''"
            @change="setPerson(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="p in personalList" :key="p.personId" :value="p.personId">
              {{ p.displayName }}（{{ p.validMessageCount.toLocaleString() }} 条）
            </option>
          </select>
        </div>
        <div v-if="allowThemeSwitch" class="tools tools--themes" role="group" aria-label="换个样式">
          <button
            v-for="t in BUILTIN_THEMES"
            :key="t.id"
            type="button"
            class="theme-dot"
            :aria-pressed="effectiveThemeId === t.id"
            @click="setTheme(t.id)"
          >
            {{ t.name }}
          </button>
        </div>
      </div>

      <header class="recap-cover">
        <p class="eyebrow">
          {{ eyebrow }}<span v-if="!bundle.frozen" class="draft">草稿</span>
        </p>
        <template v-if="effectiveView === 'personal' && activePerson">
          <h1>{{ activePerson.displayName }}</h1>
          <p v-if="activePerson.titleSnapshot" class="recap-subtitle">
            群头衔「{{ activePerson.titleSnapshot }}」
          </p>
          <p class="recap-period">{{ bundle.groupTitle }}</p>
          <p class="recap-period">{{ activePerson.periodLabel }}</p>
        </template>
        <template v-else>
          <h1>
            <template v-for="(part, i) in titleParts" :key="i">
              {{ " " }}<span>{{ part }}</span>
            </template>
          </h1>
          <p v-if="bundle.subtitle" class="recap-subtitle">{{ bundle.subtitle }}</p>
          <p class="recap-period">{{ bundle.periodLabel }}</p>
        </template>
      </header>

      <ul v-if="editorNotes.length" class="editor-notes no-print" aria-label="给编辑的提醒">
        <li v-for="note in editorNotes" :key="note">{{ note }}</li>
      </ul>

      <nav v-if="showContents" class="contents no-print" aria-label="目录">
        <button v-for="c in contents" :key="c.id" type="button" @click="goTo(c.id)">{{ c.title }}<AiMark v-if="c.ai" /></button>
      </nav>

      <StoryText v-if="intro" :story="intro" class="intro" />
      <aside v-if="personalAi.length" class="ai-zone" data-tier="ai_interpretation">
        <header><h2>解读<AiMark /></h2></header>
        <AiSectionList :sections="personalAi" compact />
      </aside>

      <div class="recap-cards">
        <SceneChapter v-for="card in chapters" :key="card.id" :card="card" class="recap-card" />
      </div>

      <section
        v-if="interpretation.length"
        id="zone-interpretation"
        class="ai-zone"
        data-tier="ai_interpretation"
        tabindex="-1"
      >
        <header>
          <h2>解读<AiMark /></h2>
        </header>
        <AiSectionList :sections="interpretation" />
      </section>

      <section
        v-if="creative.length"
        id="zone-creative"
        class="ai-zone"
        data-tier="ai_creative"
        tabindex="-1"
      >
        <header>
          <h2>创作<AiMark /></h2>
        </header>
        <AiSectionList :sections="creative" />
      </section>

      <SceneChapter v-if="closing" :card="closing" class="closing" />
      <p v-if="effectiveView === 'personal' && activePerson" class="closing closing--line">
        {{ activePerson.epilogue }}
      </p>

      <section v-if="leftOut.length" class="left-out" aria-label="没有写出来的部分">
        <p
          v-for="card in leftOut"
          :key="card.id"
          :data-availability="card.availability"
          :data-evidence="card.evidenceTier"
        >
          没有写“{{ card.title }}”：{{ missingText(card.availability) }}。
        </p>
      </section>

      <ReportColophon />

      <footer class="recap-footer">
        <p>系统提示及已撤回的消息未计入统计。部分成员以编号代称，或未予列出。</p>
        <p v-if="hasAiWords">
          标有<AiMark />的内容由人工智能依据聊天记录生成，可能与事实存在出入<template v-if="creative.length">，其中奖项与剧场纯属虚构</template>。各项数字均由程序统计得出。
        </p>
      </footer>
    </div>
  </section>
</template>

<style scoped>
.recap-scene {
  container-type: inline-size;
  box-sizing: border-box;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-body);
  font-size: 16px;
  line-height: 1.7;
  border: 1px solid var(--border);
  border-radius: 12px;
  -webkit-text-size-adjust: 100%;
}
.recap-scene--page {
  min-height: 100vh;
  border: 0;
  border-radius: 0;
}
.recap-scene :deep(*) {
  box-sizing: border-box;
}
.sheet {
  max-width: 720px;
  margin: 0 auto;
  padding: 16px 20px 40px;
}

.recap-toolbar,
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
}
.recap-toolbar {
  justify-content: space-between;
  margin: 0 -10px;
}
.tools--themes {
  margin-left: auto;
}
.recap-toolbar button,
.contents button {
  min-height: 40px;
  padding: 0 10px;
  border: 0;
  border-radius: 8px;
  background: none;
  color: var(--muted);
  font: inherit;
  font-size: 14px;
  cursor: pointer;
}
.recap-toolbar button:hover,
.contents button:hover {
  color: var(--accent);
}
.recap-toolbar .tool-pill[aria-pressed="true"] {
  background: var(--accent);
  color: var(--on-accent);
}
.recap-toolbar .theme-dot[aria-pressed="true"] {
  color: var(--ink);
  font-weight: 600;
  text-decoration: underline;
  text-decoration-color: var(--accent);
  text-decoration-thickness: 2px;
  text-underline-offset: 6px;
}
.person-select {
  width: 200px;
  min-height: 40px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: 16px;
}
button:focus-visible,
select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.recap-cover {
  padding: 56px 0 40px;
}
.recap-cover p {
  margin: 0;
}
.eyebrow {
  color: var(--accent);
  font-size: 15px;
  font-weight: 600;
}
.draft {
  margin-left: 10px;
  padding: 1px 8px;
  border-radius: 4px;
  background: var(--badge-bg);
  color: var(--badge-text);
  font-size: 13px;
}
.recap-cover h1 {
  margin: 10px 0 14px;
  font-family: var(--font-heading);
  font-size: 38px;
  line-height: 1.25;
  text-wrap: balance;
  overflow-wrap: anywhere;
}
/* Breaks a long title at its separator before breaking inside a name. */
.recap-cover h1 span {
  display: inline-block;
}
.recap-cover .recap-subtitle {
  margin-bottom: 6px;
  font-size: 19px;
}
.recap-period {
  color: var(--muted);
  font-size: 15px;
}

.editor-notes {
  margin: 0 0 24px;
  padding: 12px 16px;
  border-radius: 8px;
  background: var(--badge-bg);
  color: var(--badge-text);
  font-size: 14px;
  list-style: none;
}

.contents {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 24px;
  margin-bottom: 56px;
  padding: 8px 0;
  border: solid var(--border);
  border-width: 1px 0;
}
.contents button {
  padding: 0;
  color: var(--ink);
  font-size: 15px;
  text-align: left;
}

.ai-zone > header {
  margin-bottom: 32px;
}
.ai-zone h2 {
  margin: 0;
  color: var(--accent);
  font-size: 17px;
}
.intro {
  margin-bottom: 64px;
}
.recap-cards {
  display: grid;
  gap: 72px;
}
.recap-card {
  min-width: 0;
}

.ai-zone {
  margin: 72px 0 0;
  padding: 24px 20px;
  border-radius: 12px;
  background: var(--surface-alt);
  outline: none;
}
aside.ai-zone {
  margin: 0 0 56px;
}
.ai-zone > header {
  margin-bottom: 24px;
}
.ai-zone h2 {
  color: var(--accent-secondary);
}
.ai-zone + .ai-zone {
  margin-top: 24px;
}
.ai-zone[data-tier="ai_creative"] {
  background: none;
  border: 2px dashed var(--accent-secondary);
}

.closing {
  margin: 72px 0 0;
}
.closing--line {
  font-family: var(--font-heading);
  font-size: 22px;
}
.left-out {
  margin-top: 56px;
  color: var(--muted);
  font-size: 14px;
}
.left-out p,
.recap-footer p {
  margin: 0;
}
.recap-footer {
  margin-top: 28px;
  color: var(--muted);
  font-size: 12px;
}

/* 纸质年鉴: a bound book, with a centred title page and chapter openings. */
[data-theme="yearbook"] .recap-cover {
  margin: 24px 0 40px;
  padding: 48px 16px;
  border: solid var(--ink);
  border-width: 3px 0 1px;
  text-align: center;
}
[data-theme="yearbook"] .recap-cards {
  counter-reset: chapter;
}
[data-theme="yearbook"] .recap-card {
  counter-increment: chapter;
}
[data-theme="yearbook"] .recap-card :deep(> header) {
  text-align: center;
}
[data-theme="yearbook"] .recap-card :deep(> header)::before {
  display: block;
  margin-bottom: 4px;
  color: var(--accent-secondary);
  font-family: var(--font-heading);
  font-size: 20px;
  content: counter(chapter, cjk-ideographic);
}
[data-theme="yearbook"] .closing {
  text-align: center;
}

/* 暗黑霓虹: the accent colours carry the headings instead of rules. */
[data-theme="neon"] .recap-cover h1 {
  color: var(--accent);
}
[data-theme="neon"] .recap-card :deep(h2) {
  color: var(--accent-secondary);
}

@container (min-width: 600px) {
  .sheet {
    padding: 24px 40px 56px;
  }
  .recap-cover h1 {
    font-size: 52px;
  }
  .contents {
    grid-template-columns: repeat(3, 1fr);
  }
  .ai-zone {
    padding: 32px;
  }
}

/* 现代纪实: a magazine grid with headings in the margin. */
@container (min-width: 820px) {
  [data-theme="editorial"] .sheet {
    max-width: 1000px;
  }
  [data-theme="editorial"] .recap-cover {
    padding: 88px 0 64px;
  }
  [data-theme="editorial"] .recap-cover h1 {
    font-size: 64px;
  }
  [data-theme="editorial"] .recap-card {
    display: grid;
    grid-template-columns: 220px minmax(0, 1fr);
    gap: 48px;
    padding-top: 24px;
    border-top: 1px solid var(--border);
  }
}

@media print {
  .no-print {
    display: none !important;
  }
  .recap-scene {
    border: 0;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }
}
</style>
