<script setup lang="ts">
import { computed, ref } from "vue";
import type {
  ComparePeriodsResponse,
  GroupContributionDto,
  TermDeltaDto,
} from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import EvidenceCount from "../../shared/components/EvidenceCount.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { formatNumber, formatPercent, formatSigned } from "../../shared/labels";
import ContributionWaterfall from "./ContributionWaterfall.vue";
import type { EvidenceFilter } from "./evidence";

const props = defineProps<{ result: ComparePeriodsResponse; labelA: string; labelB: string }>();
const emit = defineEmits<{
  (e: "drill", side: "a" | "b", label: string, filter: EvidenceFilter): void;
}>();

const GROUPS = {
  continuing: { name: "持续发言", note: "两期都有发言的成员" },
  lost: { name: "不再发言", note: "只在基期发言的成员" },
  new: { name: "新增发言", note: "只在对比期发言的成员" },
} as const;
const PAIR_STATUS = {
  new: "新出现",
  strengthened: "增强",
  weakened: "减弱",
  vanished: "不再出现",
} as const;
const TERM_LISTS = [
  { key: "rising", name: "升温" },
  { key: "cooling", name: "降温" },
  { key: "entered", name: "新入榜" },
  { key: "exited", name: "退出榜" },
] as const;

const SIDES = ["a", "b"] as const;
const MODES = [
  { label: "总发言量", value: "total" },
  { label: "人均发言", value: "per_capita" },
];
const mode = ref<"total" | "per_capita">("total");
const group = ref<GroupContributionDto["group"]>("continuing");

const exp = computed(() => props.result.explanation);
const dec = computed(() => exp.value[mode.value] ?? null);
const selected = computed(() => dec.value?.groups.find((g) => g.group === group.value));

function member(key: string) {
  const m = props.result.members[key];
  return m ?? { member_key: key, display_name: "未知成员", latest_title: null, is_bot_confirmed: false };
}
function nameOf(key: string): string {
  return member(key).display_name;
}
function termChange(t: TermDeltaDto): string {
  return `${formatNumber(t.rate_a)} → ${formatNumber(t.rate_b)}`;
}
function rankMove(change: number | null | undefined, a?: number | null, b?: number | null): string {
  if (a === null || a === undefined) return "新进入网络";
  if (b === null || b === undefined) return "离开网络";
  if (!change) return "不变";
  return change > 0 ? `上升 ${change} 位` : `下降 ${-change} 位`;
}
</script>

<template>
  <PageSection title="变化来自哪些人" :note="exp.disclaimer" data-testid="explanation">
    <template v-if="dec" #actions>
      <el-segmented v-model="mode" :options="MODES" aria-label="计算方式" />
    </template>
    <AvailabilityState v-if="!dec" :status="exp.availability" :reason="exp.diagnostic_reason" />
    <template v-else>
      <ContributionWaterfall
        :data="dec"
        :label-a="labelA"
        :label-b="labelB"
        :selected="group"
        @select="group = $event"
      />
      <p class="note">
        点中间三根柱子看具体是谁。三组贡献相加等于总变化 {{ formatSigned(dec.delta) }}。
        <template v-if="mode === 'per_capita' && dec.reference === 'continuing_mean'">
          按人均算时，发言低于平均的人离开会抬高人均，所以“不再发言”的贡献可以是正数。
        </template>
      </p>
      <div v-if="selected" class="stack">
        <h3 class="subhead">{{ GROUPS[selected.group].name }}：{{ GROUPS[selected.group].note }}</h3>
        <p v-if="selected.member_count === 0" class="note">这一组没有成员。</p>
        <el-table v-else :data="selected.top_members" data-testid="contributors">
          <el-table-column label="成员" min-width="160">
            <template #default="{ row }"><MemberName :member="member(row.member_key)" /></template>
          </el-table-column>
          <el-table-column v-for="s in SIDES" :key="s" :label="s === 'a' ? labelA : labelB" align="right" min-width="90">
            <template #default="{ row }">
              <EvidenceCount
                :count="s === 'a' ? row.value_a : row.value_b"
                :label="`${nameOf(row.member_key)}，${s === 'a' ? labelA : labelB}`"
                @open="emit('drill', s, nameOf(row.member_key), { member_key: row.member_key })"
              />
            </template>
          </el-table-column>
          <el-table-column label="贡献" align="right" min-width="90">
            <template #default="{ row }">{{ formatSigned(row.contribution) }}</template>
          </el-table-column>
          <el-table-column label="占总变化" align="right" min-width="90">
            <template #default="{ row }">{{ formatPercent(row.share_of_delta) }}</template>
          </el-table-column>
          <template v-if="selected.others_count" #append>
            <p class="note others">
              其余 {{ selected.others_count }} 人合计贡献 {{ formatSigned(selected.others_contribution) }}
            </p>
          </template>
        </el-table>
      </div>
    </template>
  </PageSection>

  <PageSection
    v-if="exp.topics"
    title="话题的变化"
    :note="`提及率是每千条文字消息里提到这个词的条数，从${labelA}到${labelB}。`"
    data-testid="topics"
  >
    <AvailabilityState :status="exp.topics.availability" :reason="exp.topics.diagnostic_reason" />
    <div v-if="exp.topics.availability === 'OK'" class="columns">
      <div v-for="list in TERM_LISTS" :key="list.key" class="stack">
        <h3 class="subhead">{{ list.name }}</h3>
        <p v-if="!exp.topics[list.key].length" class="note">没有变化足够明显的词。</p>
        <el-table v-else :data="exp.topics[list.key]">
          <el-table-column prop="term" label="词" min-width="100" />
          <el-table-column label="提及率" align="right" min-width="120">
            <template #default="{ row }">{{ termChange(row as TermDeltaDto) }}</template>
          </el-table-column>
          <el-table-column v-for="s in SIDES" :key="s" :label="s === 'a' ? labelA : labelB" align="right" min-width="76">
            <template #default="{ row }">
              <EvidenceCount
                :count="s === 'a' ? row.count_a : row.count_b"
                :label="`${row.term}，${s === 'a' ? labelA : labelB}`"
                @open="emit('drill', s, `提到“${row.term}”`, { term: row.term })"
              />
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>
  </PageSection>

  <PageSection v-if="exp.network" title="互动的变化" data-testid="network">
    <AvailabilityState :status="exp.network.availability" :reason="exp.network.diagnostic_reason" />
    <div v-if="exp.network.availability === 'OK'" class="columns">
      <div class="stack">
        <h3 class="subhead">两个人之间</h3>
        <el-table :data="[...exp.network.increased_pairs, ...exp.network.decreased_pairs]">
          <el-table-column label="成员" min-width="170">
            <template #default="{ row }">
              <MemberName :member="member(row.member_a)" plain /> 和
              <MemberName :member="member(row.member_b)" plain />
            </template>
          </el-table-column>
          <el-table-column label="变化" min-width="110">
            <template #default="{ row }">
              {{ PAIR_STATUS[row.status as keyof typeof PAIR_STATUS] }} {{ formatSigned(row.delta) }}
            </template>
          </el-table-column>
          <el-table-column v-for="s in SIDES" :key="s" :label="s === 'a' ? labelA : labelB" align="right" min-width="76">
            <template #default="{ row }">
              <EvidenceCount
                :count="s === 'a' ? row.count_a : row.count_b"
                :label="`互动，${s === 'a' ? labelA : labelB}`"
                @open="
                  emit('drill', s, `${nameOf(row.member_a)} 和 ${nameOf(row.member_b)}`, {
                    pair: [row.member_a, row.member_b],
                  })
                "
              />
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div class="stack">
        <h3 class="subhead">影响力名次</h3>
        <el-table :data="exp.network.core_changes">
          <el-table-column label="成员" min-width="140">
            <template #default="{ row }"><MemberName :member="member(row.member_key)" plain /></template>
          </el-table-column>
          <el-table-column :label="labelA" align="right" min-width="76">
            <template #default="{ row }">{{ row.rank_a ?? "—" }}</template>
          </el-table-column>
          <el-table-column :label="labelB" align="right" min-width="76">
            <template #default="{ row }">{{ row.rank_b ?? "—" }}</template>
          </el-table-column>
          <el-table-column label="升降" min-width="100">
            <template #default="{ row }">{{ rankMove(row.rank_change, row.rank_a, row.rank_b) }}</template>
          </el-table-column>
        </el-table>
      </div>
    </div>
  </PageSection>
</template>

<style scoped>
.others {
  padding: 10px 2px;
}
</style>
