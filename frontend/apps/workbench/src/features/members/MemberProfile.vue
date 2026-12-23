<script setup lang="ts">
import { computed } from "vue";
import AiNoteCard from "../../shared/ai/AiNoteCard.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import type { PersonRow, WordHabit } from "./types";

const props = defineProps<{
  person: PersonRow;
  habit: WordHabit | null;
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

    <div v-if="!who.is_bot_confirmed" class="stack part">
      <h3 class="subhead">群聊 MBTI</h3>
      <AiNoteCard
        v-if="person.valid_message_count >= 30"
        kind="mbti"
        :target="person.member_key"
        ask="让 AI 测一测"
        hint="只看群里说过的话，仅供娱乐。约 1 万 token"
      />
      <p v-else class="note">本人至少说过 30 条才测得出来。</p>
    </div>
  </PageSection>
</template>

<style scoped>
.facts {
  margin: 0;
}
.facts div {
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
</style>
