<script setup lang="ts">
import { computed } from "vue";
import AiNoteCard from "../../shared/ai/AiNoteCard.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import type { AxisKey, BehaviorCard, PersonRow, WordHabit } from "./types";

const props = defineProps<{
  person: PersonRow;
  habit: WordHabit | null;
  card: BehaviorCard | null;
  cardNote: string;
  cardMissing: string | null;
  loading: boolean;
}>();

const store = useWorkbenchStore();
const member = useMembers();
const who = computed(() => member(props.person.member_key));

const facts = computed(() => {
  const p = props.person;
  return [
    ["发言", `${formatNumber(p.valid_message_count)} 条`],
    ["活跃", `${p.span_calendar_days} 天里的 ${p.active_days} 天`],
    ["连续发言", `最长 ${p.longest_streak_days} 天`],
    ["平均每条", `${formatNumber(p.avg_chars_per_analyzable, 1)} 个字`],
    ["最常出现", `${p.peak_hour} 点到 ${p.peak_hour + 1} 点`],
    ["深夜发言", formatPercent(p.night_share, 0)],
    ["图片和贴纸", `${formatNumber(p.image_count)} 张图片，${formatNumber(p.sticker_count)} 张贴纸`],
  ];
});

/** What each letter means here: always relative to the middle of this group. */
const AXES: { key: AxisKey; name: string; high: string; low: string }[] = [
  { key: "EI", name: "活跃日的发言量", high: "说得多", low: "说得少" },
  { key: "NS", name: "用词的丰富程度", high: "用词杂", low: "用词专" },
  { key: "FT", name: "和人互动的比例", high: "爱互动", low: "爱自说自话" },
  { key: "JP", name: "出勤和作息", high: "很规律", low: "较随性" },
];
const isHigh = (a: { value: number; median: number }) => a.value >= a.median;

function openMessages(): void {
  void store.openWindowDrilldown(`${who.value.display_name}的发言`, {
    member_keys: [props.person.member_key],
  });
}
</script>

<template>
  <PageSection :title="who.display_name" :note="who.latest_title ? `头衔：${who.latest_title}` : null">
    <template #actions>
      <el-button @click="openMessages">看发言原文</el-button>
    </template>
    <MemberName v-if="who.is_bot_confirmed" :member="who" class="note" />
    <AiNoteCard
      v-if="!who.is_bot_confirmed && person.valid_message_count >= 30"
      kind="member"
      :target="person.member_key"
      ask="让 AI 写一段小传"
      hint="约 1 万 token"
    />

    <dl class="facts">
      <div v-for="[name, value] in facts" :key="name">
        <dt>{{ name }}</dt>
        <dd>{{ value }}</dd>
      </div>
    </dl>

    <div class="stack part">
      <h3 class="subhead">比别人更爱用的词</h3>
      <div v-if="habit?.eligible && habit.terms.length" class="cluster">
        <el-tag v-for="t in habit.terms" :key="t.term" size="large" type="info" effect="plain" disable-transitions>
          {{ t.term }}<span class="count">{{ t.member_tf }}</span>
        </el-tag>
      </div>
      <p v-else class="note">{{ loading ? "正在统计…" : (habit?.reason ?? "文字消息太少，看不出用词特点。") }}</p>
    </div>

    <div class="stack part">
      <h3 class="subhead">聊天习惯<strong v-if="card" class="code">{{ card.code }}</strong></h3>
      <template v-if="card">
        <dl class="axes">
          <div v-for="a in AXES" :key="a.key">
            <dt>{{ a.name }}</dt>
            <dd>
              <strong>{{ card.axes[a.key].letter }}</strong>
              {{ isHigh(card.axes[a.key]) ? a.high : a.low }}
              <span class="note">{{ card.axes[a.key].is_boundary_tie ? "正好居中" : isHigh(card.axes[a.key]) ? "高于群里一半的人" : "低于群里一半的人" }}</span>
            </dd>
          </div>
        </dl>
        <p class="note">{{ cardNote }}</p>
      </template>
      <p v-else class="note">
        {{ loading ? "正在统计…" : (cardMissing ?? "群里至少 5 人发言、本人至少 30 条，才能得出这一项。") }}
      </p>
    </div>
  </PageSection>
</template>

<style scoped>
.facts,
.axes {
  margin: 0;
}
.facts div,
.axes div {
  display: grid;
  grid-template-columns: 8.5em minmax(0, 1fr);
  gap: 8px;
  padding: 7px 0;
  border-bottom: 1px solid var(--line);
}
dt {
  color: var(--ink-3);
}
dd {
  margin: 0;
}
.part {
  gap: 10px;
}
.count {
  margin-left: 6px;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}
.code {
  margin-left: 10px;
  font-size: 18px;
  letter-spacing: 0.06em;
}
.axes strong {
  display: inline-block;
  width: 1.4em;
}
.axes .note {
  margin-left: 6px;
}
</style>
