<script setup lang="ts">
import { computed, ref } from "vue";
import { useAiStore } from "../../stores/ai";
import { guessTokens, tokenText } from "../../shared/ai/labels";
import { useAiNotes } from "../../shared/ai/useAiNotes";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { useMetrics } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import MemberProfile from "./MemberProfile.vue";
import ParticipationTimeline from "./ParticipationTimeline.vue";
import type { PersonRow, TimelineLane, TitleSnapshot, WordHabit } from "./types";

const store = useWorkbenchStore();
const member = useMembers();
const words = useMetrics("word");
const life = useMetrics("life");

const ai = useAiStore();
const portraits = useAiNotes("member");
const mbti = useAiNotes("mbti");
/** People who talk enough to say something about, most active first, and have no text yet. */
const without = (notes: ReturnType<typeof useAiNotes>) =>
  profiles.value
    .filter((p) => p.valid_message_count >= 30 && !member(p.member_key).is_bot_confirmed && !notes.any(p.member_key))
    .slice(0, 20)
    .map((p) => p.member_key);
const unwritten = computed(() => without(portraits));
const untested = computed(() => without(mbti));
const selectedKey = ref<string | null>(null);
const people = computed(
  () =>
    (store.metrics["person.profiles"]?.data ?? null) as {
      profiles: PersonRow[];
      title_snapshot: TitleSnapshot | null;
    } | null,
);
const profiles = computed(() => people.value?.profiles ?? []);
const titles = computed(() => people.value?.title_snapshot ?? null);
const selected = computed(
  () => profiles.value.find((p) => p.member_key === selectedKey.value) ?? profiles.value[0] ?? null,
);
const byMember = <T extends { member_key: string }>(list: unknown): T | null =>
  ((list ?? []) as T[]).find((x) => x.member_key === selected.value?.member_key) ?? null;
const habit = computed(() => byMember<WordHabit>(words.envelope("word.habit")?.data?.members));
const timeline = computed(() => life.envelope("life.trajectory"));
const lanes = computed(() => (timeline.value?.data?.lanes ?? []) as TimelineLane[]);
const weeks = computed(() => (timeline.value?.data?.week_labels ?? []) as string[]);
</script>

<template>
  <el-skeleton v-if="!people && store.loading" animated :rows="12" />
  <div v-else class="page-stack">
    <div class="master-detail">
      <PageSection :title="`发言榜（${profiles.length} 人）`" note="点一行看这个人的详情，点表头可以换排序。">
        <template v-if="unwritten.length > 1 || untested.length > 1" #actions>
          <el-button
            v-if="untested.length > 1"
            :loading="ai.starting || ai.isWriting('mbti')"
            @click="ai.generate({ kind: 'mbti', targets: untested })"
          >
            让 AI 测 {{ untested.length }} 个人的 MBTI（约 {{ tokenText(guessTokens(untested.map(() => 400))) }}）
          </el-button>
          <el-button
            v-if="unwritten.length > 1"
            :loading="ai.starting || ai.isWriting('member')"
            @click="ai.generate({ kind: 'member', targets: unwritten })"
          >
            让 AI 给 {{ unwritten.length }} 个人写小传（约 {{ tokenText(guessTokens(unwritten.map(() => 400))) }}）
          </el-button>
        </template>
        <el-table
          :data="profiles"
          row-key="member_key"
          highlight-current-row
          :current-row-key="selected?.member_key"
          max-height="720"
          class="people"
          @row-click="(row: PersonRow) => (selectedKey = row.member_key)"
        >
          <el-table-column prop="rank" label="#" width="42" />
          <el-table-column label="成员" min-width="140">
            <template #default="{ row }">
              <button type="button" class="person" @click="selectedKey = row.member_key">
                <MemberName :member="member(row.member_key)" />
              </button>
              <span v-if="mbti.note(row.member_key)?.title" class="note mbti">{{ mbti.note(row.member_key)?.title }}</span>
              <span v-if="portraits.note(row.member_key)?.title" class="note epithet">{{ portraits.note(row.member_key)?.title }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="valid_message_count" label="发言" width="88" align="right" sortable>
            <template #default="{ row }">{{ formatNumber(row.valid_message_count) }}</template>
          </el-table-column>
          <el-table-column prop="active_days" label="活跃天数" width="98" align="right" sortable />
          <el-table-column prop="longest_streak_days" label="最长连续" width="98" align="right" sortable />
          <el-table-column prop="interactions_sent" label="找别人" width="84" align="right" sortable />
          <el-table-column prop="interactions_recv" label="被人找" width="84" align="right" sortable />
        </el-table>
      </PageSection>
      <MemberProfile
        v-if="selected"
        class="detail"
        :person="selected"
        :habit="habit"
        :loading="words.busy.value"
      />
    </div>

    <PageSection title="谁在什么时候活跃" note="一格是一周，颜色越深说得越多。">
      <AvailabilityState v-if="timeline" :status="timeline.availability" :reason="timeline.diagnostic_reason" />
      <ParticipationTimeline v-if="lanes.length" :lanes="lanes" :weeks="weeks" />
      <el-skeleton v-else-if="life.busy.value" animated :rows="6" />
    </PageSection>

    <PageSection
      v-if="titles?.holders.length"
      :title="`群头衔（${titles.holder_count} 人）`"
      :note="titles.disclaimer"
    >
      <ul class="titles">
        <li v-for="h in titles.holders" :key="h.member_key">
          <strong>{{ h.latest_title }}</strong>
          <span><MemberName :member="member(h.member_key)" plain /></span>
        </li>
      </ul>
    </PageSection>
  </div>
</template>

<style scoped>
.master-detail {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(300px, 1fr);
  gap: 44px 40px;
  align-items: start;
}
.detail {
  position: sticky;
  top: 20px;
}
@media (max-width: 1180px) {
  .master-detail {
    grid-template-columns: minmax(0, 1fr);
  }
  .detail {
    position: static;
  }
}
.people :deep(.el-table__row) {
  cursor: pointer;
}
.person {
  padding: 0;
  border: 0;
  background: none;
  color: var(--ink);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.mbti {
  margin-left: 8px;
  letter-spacing: 0.06em;
}
.epithet {
  display: block;
}
.titles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 16px 20px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.titles li {
  display: grid;
  padding-left: 12px;
  border-left: 1px solid var(--line);
}
.titles span {
  color: var(--ink-3);
}
</style>
