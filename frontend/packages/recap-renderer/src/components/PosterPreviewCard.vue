<script setup lang="ts">
import { computed } from "vue";
import type { PersonalSceneBundle, SceneBundle } from "../contracts/scene";
import { resolveThemeManifest } from "../themes/manifests";

const props = defineProps<{
  bundle: SceneBundle;
  scope?: "group" | "personal";
  person?: PersonalSceneBundle | null;
}>();

const theme = computed(() => resolveThemeManifest(props.bundle.themeId));
const themeStyle = computed(() => {
  const t = theme.value.tokens;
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

const ps = computed(() => props.bundle.posterSummary ?? {});
</script>

<template>
  <article class="poster-sheet" :data-theme="bundle.themeId" :style="themeStyle">
    <div class="poster-ribbon" />
    <div class="poster-body">
      <div class="poster-badge-row">
        <span class="poster-badge">
          {{ scope === "personal" ? `个人专属海报 · ${bundle.periodBadge ?? "阶段回顾"}` : (bundle.periodBadge ?? "群聊回顾") }}
        </span>
        <span class="poster-theme-tag">{{ theme.name }}</span>
      </div>

      <template v-if="scope === 'personal' && person">
        <h2 class="poster-title">{{ person.displayName }}</h2>
        <p class="poster-sub">
          <span v-if="person.titleSnapshot">头衔快照：{{ person.titleSnapshot }} · </span>
          {{ bundle.groupTitle }} · {{ bundle.periodLabel }}
        </p>

        <div class="poster-kpis">
          <div class="pk"><span>有效发言</span><strong>{{ person.validMessageCount.toLocaleString() }}</strong></div>
          <div class="pk"><span>群内排名</span><strong>#{{ person.rank }}</strong></div>
          <div class="pk"><span>活跃 / 连签</span><strong>{{ person.activeDays }}天 / {{ person.longestStreakDays }}天</strong></div>
          <div class="pk"><span>常出没时段</span><strong>{{ String(person.peakHour).padStart(2, "0") }}:00</strong></div>
        </div>

        <div v-if="person.behaviorCode" class="poster-beh">
          <span>行为四字母卡（趣味互动偏好 · 非心理测评）</span>
          <strong>{{ person.behaviorCode }}</strong>
        </div>

        <div v-if="person.topWords && person.topWords.length" class="poster-words">
          <span v-for="w in person.topWords" :key="w" class="word-chip">{{ w }}</span>
        </div>

        <p v-if="person.topPartner" class="poster-partner">最亲密互动搭档：{{ person.topPartner }}</p>

        <div v-if="person.aiLines && person.aiLines.length" class="poster-ai">
          <small>AI 解读 · 非统计事实</small>
          <p v-for="(line, idx) in person.aiLines" :key="`ai-${idx}`">{{ line }}</p>
        </div>

        <div v-if="person.topStickers && person.topStickers.length" class="poster-stickers">
          <div v-for="(st, idx) in person.topStickers.slice(0, 4)" :key="`${st.md5}-${idx}`" class="pst">
            <img v-if="st.dataUri" :src="st.dataUri" :alt="`常用贴纸 ${idx + 1}`">
            <span v-else class="pst-ph">缺图</span>
            <small>#{{ idx + 1 }} · {{ st.count }}</small>
          </div>
        </div>

        <p v-if="person.epilogue" class="poster-epilogue">{{ person.epilogue }}</p>
      </template>

      <template v-else>
        <h2 class="poster-title">{{ bundle.groupTitle }}</h2>
        <p class="poster-sub">{{ bundle.periodLabel }}</p>

        <div class="poster-kpis">
          <div class="pk"><span>有效发言</span><strong>{{ (ps.validMessages ?? 0).toLocaleString() }}</strong></div>
          <div class="pk"><span>观察发言人</span><strong>{{ ps.speakerCount ?? 0 }} 人</strong></div>
          <div class="pk"><span>活跃 / 自然日</span><strong>{{ ps.activeDays ?? 0 }} / {{ ps.spanCalendarDays ?? 0 }}</strong></div>
          <div class="pk"><span>高峰时段</span><strong>{{ String(ps.peakHour ?? 0).padStart(2, "0") }}:00</strong></div>
        </div>

        <div v-if="ps.topWords && ps.topWords.length" class="poster-words">
          <span v-for="w in ps.topWords.slice(0, 8)" :key="w" class="word-chip">{{ w }}</span>
        </div>

        <div v-if="(ps.topSpeakers && ps.topSpeakers.length) || (ps.topPairs && ps.topPairs.length)" class="poster-cols">
          <div class="poster-col">
            <h4>活跃发言排行</h4>
            <ol class="poster-rank-list">
              <li v-for="(sp, idx) in (ps.topSpeakers ?? []).slice(0, 4)" :key="`sp-${idx}`">
                <span>#{{ idx + 1 }} {{ sp.name }}</span>
                <strong>{{ sp.count.toLocaleString() }}</strong>
              </li>
            </ol>
          </div>
          <div class="poster-col">
            <h4>高频互动搭档</h4>
            <ol class="poster-rank-list">
              <li v-for="(pr, idx) in (ps.topPairs ?? []).slice(0, 4)" :key="`pr-${idx}`">
                <span>#{{ idx + 1 }} {{ pr.label }}</span>
                <strong>{{ pr.count }}</strong>
              </li>
            </ol>
          </div>
        </div>

        <div v-if="ps.aiLines && ps.aiLines.length" class="poster-ai">
          <small>AI 解读 · 非统计事实</small>
          <p v-for="(line, idx) in ps.aiLines" :key="`ai-${idx}`">{{ line }}</p>
        </div>

        <div v-if="ps.topStickers && ps.topStickers.length" class="poster-stickers">
          <div v-for="(st, idx) in ps.topStickers.slice(0, 4)" :key="`${st.md5}-${idx}`" class="pst">
            <img v-if="st.dataUri" :src="st.dataUri" :alt="`贴纸 ${idx + 1}`">
            <span v-else class="pst-ph">缺图</span>
            <small>#{{ idx + 1 }} · {{ st.count }}</small>
          </div>
        </div>

        <p v-if="bundle.epilogue" class="poster-epilogue">{{ bundle.epilogue }}</p>
      </template>

      <footer class="poster-foot">
        <span>QQ GROUP YEARBOOK · {{ bundle.frozen ? "已冻结快照" : "工坊预览" }}</span>
        <span>本地离线生成 · 零外网依赖</span>
      </footer>
    </div>
  </article>
</template>

<style scoped>
.poster-sheet {
  background: var(--bg);
  color: var(--ink);
  border: 1px solid var(--border);
  border-radius: 16px;
  overflow: hidden;
  font-family: var(--font-body);
  max-width: 440px;
}
.poster-ribbon {
  height: 8px;
  background: linear-gradient(90deg, var(--accent) 0%, var(--accent) 72%, var(--accent-secondary) 72%, var(--accent-secondary) 100%);
}
.poster-body {
  padding: 20px;
  display: grid;
  gap: 14px;
}
.poster-badge-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.poster-badge {
  font-size: 11px;
  font-weight: 700;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--badge-bg);
  color: var(--badge-text);
}
.poster-theme-tag {
  font-size: 11px;
  color: var(--muted);
}
.poster-title {
  margin: 0;
  font-size: 22px;
  font-family: var(--font-heading);
  line-height: 1.25;
}
.poster-sub {
  margin: -8px 0 0;
  font-size: 12px;
  color: var(--muted);
}
.poster-kpis {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.pk {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.pk span {
  font-size: 11px;
  color: var(--muted);
}
.pk strong {
  font-size: 17px;
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}
.poster-beh {
  background: var(--surface);
  border: 1px solid var(--accent);
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.poster-beh span {
  font-size: 11px;
  color: var(--muted);
}
.poster-beh strong {
  font-size: 22px;
  letter-spacing: 0.1em;
  color: var(--accent);
}
.poster-words {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.word-chip {
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.poster-partner {
  margin: 0;
  font-size: 13px;
  color: var(--accent-secondary);
  font-weight: 600;
}
.poster-cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.poster-col {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 9px 10px;
}
.poster-col h4 {
  margin: 0 0 6px;
  font-size: 11px;
  color: var(--muted);
}
.poster-rank-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 4px;
}
.poster-rank-list li {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  font-size: 11px;
}
.poster-rank-list li span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.poster-rank-list li strong {
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}
.poster-epilogue {
  margin: 0;
  padding: 9px 11px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--muted);
}
.poster-ai {
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--surface-alt);
}
.poster-ai small {
  font-size: 11px;
  color: var(--accent-secondary);
}
.poster-ai p {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.6;
}
.poster-stickers {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
}
.pst {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 6px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}
.pst img {
  width: 56px;
  height: 56px;
  object-fit: contain;
}
.pst-ph {
  width: 56px;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  color: var(--muted);
  background: var(--surface-alt);
  border-radius: 6px;
}
.pst small {
  font-size: 10px;
  color: var(--muted);
}
.poster-foot {
  border-top: 1px solid var(--border);
  padding-top: 10px;
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  color: var(--muted);
}
</style>
