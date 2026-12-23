<script setup lang="ts">
import { computed, ref } from "vue";
import { AiMark } from "@qq-group-yearbook/recap-renderer";
import { useAiNotes } from "../../shared/ai/useAiNotes";
import { useQuips } from "../../shared/ai/useQuips";
import { categoryAxis, legend, SERIES, tooltip, valueAxis } from "../../shared/charts/theme";
import type { ChartOption } from "../../shared/charts/echarts";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import EChartBox from "../../shared/components/EChartBox.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import EvidenceCount from "../../shared/components/EvidenceCount.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import { useMetrics } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber } from "../../shared/labels";
import { periodRange } from "../../shared/time";
import { useAiStore } from "../../stores/ai";
import { useWorkbenchStore } from "../../stores/workbench";
import type { CloudWord, NumericMeme, RepeatChain, TopicTrends, TrendEntry } from "./types";

defineEmits<{ (e: "trace", term: string): void }>();

const PERIODS = [
  { value: "monthly", label: "按月" },
  { value: "weekly", label: "按周" },
  { value: "daily", label: "按日" },
];
const CHANGES = [
  { value: "rising", label: "升温" },
  { value: "new_entry", label: "新出现" },
  { value: "comeback", label: "又火了" },
  { value: "cooling", label: "降温" },
];
const STAGES: Record<string, string> = {
  emerging: "刚出现",
  peaking: "正火",
  sustained: "一直有人说",
  revived: "沉寂后又火",
  fading: "慢慢没人说了",
};

const store = useWorkbenchStore();
const member = useMembers();
const word = useMetrics("word");
const topic = useMetrics("topic");
const meme = useMetrics("meme");
const period = ref<"daily" | "weekly" | "monthly">("monthly");
const change = ref<"rising" | "new_entry" | "comeback" | "cooling">("rising");

const topicEnvelope = computed(() => topic.envelope("topic.trends"));
const trends = computed(() => (topicEnvelope.value?.data ?? null) as unknown as TopicTrends | null);
const block = computed(() => trends.value?.[period.value] ?? null);
const changes = computed(() => (block.value?.[change.value] ?? []).slice(0, 12));
const ai = useAiStore();
const told = useAiNotes("term");
const quips = useQuips();
/** Words the AI found too ordinary are left out until the user asks for them. */
const everyWord = ref(false);
const isKept = (term: string) => everyWord.value || (told.note(term)?.keep ?? true);
const words = computed(() => (word.envelope("word.overview")?.data?.cloud ?? []) as CloudWord[]);
const cloud = computed(() => words.value.filter((w) => isKept(w.term)).slice(0, told.all.value.size ? 24 : 12));
const dropped = computed(() => [...told.all.value.values()].filter((n) => !n.keep && !n.hidden).length);
/** Whole messages people keep repeating, once the AI has said which ones mean something here. */
const sayings = computed(() =>
  ((meme.envelope("meme.overview")?.data?.hot ?? []) as { text: string; count: number; unique_users: number; sample_msg_ids: string[] }[])
    .filter((m) => told.note(m.text)?.keep && told.note(m.text)?.text)
    .slice(0, 20),
);
const memes = computed(() => meme.envelope("meme.overview")?.data as
  | { repeat?: { top_chains?: RepeatChain[] }; numeric?: NumericMeme[] }
  | null
  | undefined);
const chains = computed(() => memes.value?.repeat?.top_chains?.slice(0, 12) ?? []);
const numbers = computed(() => memes.value?.numeric?.slice(0, 12) ?? []);
const lifecycle = computed(() => trends.value?.lifecycle?.slice(0, 12) ?? []);
const failure = computed(() => [word, topic, meme].find((q) => q.error.value));

const option = computed<ChartOption | null>(() => {
  const b = block.value;
  if (!b?.periods.length || !b.series.length) return null;
  return {
    color: [...SERIES],
    tooltip: { ...tooltip, trigger: "axis" },
    legend,
    grid: { left: 44, right: 16, top: 60, bottom: 28 },
    xAxis: categoryAxis(b.periods.map((p) => p.period), { boundaryGap: false }),
    yAxis: valueAxis("每千条文字消息里提到的条数"),
    series: b.series.slice(0, 6).map((s) => ({
      name: s.term,
      type: "line",
      showSymbol: false,
      lineStyle: { width: 2 },
      emphasis: { focus: "series" },
      data: s.points.map((p) => p.mention_rate),
    })),
  };
});
/** The exact list cannot respect the message type filter; the stored samples do. */
const canOpen = computed(() => !store.filters.elemType);
/** Some results need several people by definition. */
const onePerson = computed(() => Boolean(store.filters.memberKey));
type Side = "curr" | "prev";
/** All entries of one block compare the same two periods. */
const periodLabel = (side: Side) =>
  changes.value[0]?.[`${side}_period`] ?? (side === "curr" ? "这一期" : "上一期");

function openTerm(entry: TrendEntry, side: Side): void {
  const period = entry[`${side}_period`];
  void store.openCounted(
    `${period} 提到“${entry.term}”的消息`,
    { term: entry.term },
    periodRange(period, store.filters.timezone),
  );
}
function showExamples(entry: TrendEntry): void {
  if (!canOpen.value) {
    void store.openMessages(`提到“${entry.term}”的几个例子`, entry.sample_msg_ids, [entry.term]);
  } else {
    // A word that has just disappeared has its examples in the period before.
    openTerm(entry, entry.curr_doc_freq ? "curr" : "prev");
  }
}
const signed = (value: number) => `${value > 0 ? "+" : "\u2212"}${formatNumber(Math.abs(value))}‰`;
</script>

<template>
  <div class="page-stack">
    <ErrorNotice :message="failure?.error.value ?? null" :retry="failure?.reload" />
    <PageSection title="热词的起落">
      <template #actions>
        <el-segmented v-model="period" :options="PERIODS" aria-label="统计周期" />
      </template>
      <AvailabilityState
        v-if="topicEnvelope"
        :status="topicEnvelope.availability"
        :reason="topicEnvelope.diagnostic_reason"
      />
      <EChartBox v-if="option" :option="option" height="340px" label="主要热词的提及率" />
      <template v-else-if="topic.busy.value">
        <p class="note">正在统计热词，消息多时第一次要等几秒。</p>
        <el-skeleton animated :rows="6" />
      </template>
    </PageSection>

    <div class="columns">
      <PageSection title="和上一期相比" note="点数字或“看例子”，会列出提到这个词的消息。">
        <template #actions>
          <el-segmented v-model="change" :options="CHANGES" aria-label="变化类型" />
        </template>
        <el-table v-if="changes.length" :data="changes" row-key="term">
          <el-table-column prop="term" label="词" min-width="110" />
          <el-table-column
            v-for="side in ['prev', 'curr'] as const"
            :key="side"
            :label="periodLabel(side)"
            align="right"
            min-width="88"
          >
            <template #default="{ row }">
              <EvidenceCount
                v-if="canOpen"
                :count="row[`${side}_doc_freq`]"
                :label="`提到“${row.term}”，${row[`${side}_period`]}`"
                @open="openTerm(row as TrendEntry, side)"
              />
              <template v-else>{{ row[`${side}_doc_freq`] }}</template>
            </template>
          </el-table-column>
          <el-table-column label="提及率变化" align="right" min-width="110">
            <template #default="{ row }">{{ signed(row.delta_rate) }}</template>
          </el-table-column>
          <el-table-column width="84" align="right">
            <template #default="{ row }">
              <el-button v-if="canOpen || row.sample_msg_ids.length" link type="primary" @click="showExamples(row as TrendEntry)">
                看例子
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <p v-else-if="block" class="note">这一期没有这类词。</p>
        <el-skeleton v-else-if="topic.busy.value" animated :rows="6" />
        <p v-else class="note">这个范围内没有可以比较的词。</p>
      </PageSection>

      <PageSection title="说得最多的词" note="点一个词查它的来历。">
        <template #actions>
          <el-button v-if="quips.missing.value.length" :loading="quips.writing.value" @click="quips.write()">
            给 {{ quips.missing.value.length }} 个词补写锐评
          </el-button>
          <el-button
            :loading="ai.starting || ai.isWriting('term')"
            @click="ai.generate({ kind: 'term', targets: [] })"
          >
            {{ told.all.value.size ? "让 AI 重新挑一遍" : "让 AI 挑词、解释和锐评（约 2 万 token）" }}
          </el-button>
        </template>
        <RankList
          v-if="cloud.length"
          :id="(w) => w.term"
          :items="cloud"
          :rank="(w) => w.rank"
          :value="(w) => w.doc_freq"
          :text="(w) => `${formatNumber(w.doc_freq)} 条`"
          :action="(w) => `查“${w.term}”的来历`"
          @open="$emit('trace', $event.term)"
        >
          <template #default="{ item }">
            {{ item.term }}<span v-if="told.note(item.term)?.text" class="note meaning">{{ told.note(item.term)?.text }}</span>
            <span v-if="told.note(item.term)?.quip" class="meaning quip">{{ told.note(item.term)?.quip }}<AiMark /></span>
          </template>
        </RankList>
        <el-skeleton v-else-if="word.busy.value" animated :rows="6" />
        <p v-else class="note">文字消息太少，没有词可以统计。</p>
        <p v-if="dropped" class="note">
          AI 去掉了 {{ dropped }} 个太普通的词。
          <el-button link type="primary" @click="everyWord = !everyWord">{{ everyWord ? "不看它们" : "全部显示" }}</el-button>
        </p>
      </PageSection>
    </div>

    <PageSection v-if="sayings.length" title="群里的梗" note="大家整句重复说的话。报告里只放锐评。">
      <el-table :data="sayings" row-key="text">
        <el-table-column prop="text" label="梗" min-width="120" />
        <el-table-column label="什么意思" min-width="280">
          <template #default="{ row }">{{ told.note(row.text)?.text }}<AiMark /></template>
        </el-table-column>
        <el-table-column label="锐评" min-width="240">
          <template #default="{ row }">
            <template v-if="told.note(row.text)?.quip">{{ told.note(row.text)?.quip }}<AiMark /></template>
            <span v-else class="note">还没有</span>
          </template>
        </el-table-column>
        <el-table-column prop="count" label="次数" width="90" align="right" sortable />
        <el-table-column prop="unique_users" label="人数" width="90" align="right" sortable />
        <el-table-column width="100" align="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="$emit('trace', row.text)">查来历</el-button>
          </template>
        </el-table-column>
      </el-table>
    </PageSection>

    <PageSection title="接龙复读" note="至少 3 条、2 个人以上才算，一个人刷屏不算。">
      <el-table v-if="chains.length" :data="chains" row-key="anchor_msg_id">
        <el-table-column label="复读的话" min-width="240">
          <template #default="{ row }"><span class="chain">{{ row.text }}</span></template>
        </el-table-column>
        <el-table-column prop="length" label="连续条数" width="110" align="right" sortable />
        <el-table-column prop="unique_users" label="人数" width="90" align="right" sortable />
        <el-table-column label="谁起的头" min-width="130">
          <template #default="{ row }"><MemberName :member="member(row.initiator_member_key)" plain /></template>
        </el-table-column>
        <el-table-column width="100" align="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="store.openMessageContext(row.anchor_msg_id, `复读：${row.text}`)">
              看现场
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-skeleton v-else-if="meme.busy.value" animated :rows="5" />
      <p v-else class="note">{{ onePerson ? "接龙要两个人以上，只看一个人时没有。" : "这个范围内没有接龙复读。" }}</p>
    </PageSection>

    <div class="columns">
      <PageSection title="数字梗" note="已经去掉时间、日期、版本号和长号码。">
        <el-table v-if="numbers.length" :data="numbers" row-key="number">
          <el-table-column prop="number" label="数字" min-width="90" />
          <el-table-column prop="count" label="次数" align="right" min-width="70" />
          <el-table-column prop="unique_users" label="人数" align="right" min-width="70" />
          <el-table-column prop="active_days" label="天数" align="right" min-width="70" />
          <el-table-column width="84" align="right">
            <template #default="{ row }">
              <el-button
                v-if="row.sample_msg_ids?.[0]"
                link
                type="primary"
                @click="store.openMessages(`说“${row.number}”的几个例子`, row.sample_msg_ids, [row.number])"
              >
                看例子
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-skeleton v-else-if="meme.busy.value" animated :rows="5" />
        <p v-else class="note">
          {{ onePerson ? "数字梗要两个人以上说过，只看一个人时没有。" : "没有数字被至少 2 个人、在 2 天里说过 3 次以上。" }}
        </p>
      </PageSection>

      <PageSection title="热词的一生">
        <el-table v-if="lifecycle.length" :data="lifecycle" row-key="term">
          <el-table-column prop="term" label="词" min-width="90" />
          <el-table-column label="现在" min-width="110">
            <template #default="{ row }">{{ STAGES[row.stage] ?? row.stage }}</template>
          </el-table-column>
          <el-table-column prop="first_period" label="最早" min-width="86" />
          <el-table-column prop="peak_period" label="最火" min-width="86" />
          <el-table-column prop="last_period" label="最近" min-width="86" />
        </el-table>
        <el-skeleton v-else-if="topic.busy.value" animated :rows="5" />
        <p v-else class="note">记录的时间太短，看不出热词的完整变化。</p>
      </PageSection>
    </div>
  </div>
</template>

<style scoped>
.meaning {
  display: block;
}
.quip {
  font-size: 13px;
}
.chain {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
</style>
