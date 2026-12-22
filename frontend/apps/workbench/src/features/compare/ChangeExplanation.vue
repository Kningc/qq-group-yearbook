<script setup lang="ts">
import { computed, ref } from "vue";
import type {
  ComparePeriodsResponse,
  GroupContributionDto,
  TermDeltaDto,
} from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import MemberName from "../../shared/components/MemberName.vue";
import { formatNumber, formatPercent, formatSigned } from "../../shared/labels";
import ContributionWaterfall from "./ContributionWaterfall.vue";
import EvidenceCount from "./EvidenceCount.vue";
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
  <div class="stack">
    <section class="panel" data-testid="explanation">
      <h3>变化来自哪些成员</h3>
      <p class="hint">{{ exp.disclaimer }}</p>
      <AvailabilityState
        v-if="!dec"
        :status="exp.availability"
        :reason="exp.diagnostic_reason"
      />
      <template v-else>
        <div class="controls">
          <button
            type="button"
            :class="{ 'btn-primary': mode === 'total' }"
            :aria-pressed="mode === 'total'"
            @click="mode = 'total'"
          >
            总发言量
          </button>
          <button
            type="button"
            :class="{ 'btn-primary': mode === 'per_capita' }"
            :aria-pressed="mode === 'per_capita'"
            @click="mode = 'per_capita'"
          >
            人均发言
          </button>
        </div>
        <ContributionWaterfall
          :data="dec"
          :label-a="labelA"
          :label-b="labelB"
          :selected="group"
          @select="group = $event"
        />
        <p class="hint">
          三组贡献相加等于总变化 {{ formatSigned(dec.delta) }}。
          <template v-if="mode === 'per_capita' && dec.reference === 'continuing_mean'">
            人均口径下，低于平均水平的成员离开会抬高人均，所以“不再发言”的贡献可以为正。
          </template>
        </p>
        <div v-if="selected" class="table-wrap">
          <h4>{{ GROUPS[selected.group].name }}：{{ GROUPS[selected.group].note }}</h4>
          <p v-if="selected.member_count === 0" class="hint">这一组没有成员。</p>
          <table v-else data-testid="contributors">
            <thead>
              <tr>
                <th>成员</th>
                <th class="num">{{ labelA }}</th>
                <th class="num">{{ labelB }}</th>
                <th class="num">贡献</th>
                <th class="num">占总变化</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in selected.top_members" :key="m.member_key">
                <td><MemberName :member="member(m.member_key)" /></td>
                <td class="num">
                  <EvidenceCount
                    :count="m.value_a"
                    :label="`${m.display_name}，${labelA}`"
                    @open="emit('drill', 'a', nameOf(m.member_key), { member_key: m.member_key })"
                  />
                </td>
                <td class="num">
                  <EvidenceCount
                    :count="m.value_b"
                    :label="`${m.display_name}，${labelB}`"
                    @open="emit('drill', 'b', nameOf(m.member_key), { member_key: m.member_key })"
                  />
                </td>
                <td class="num">{{ formatSigned(m.contribution) }}</td>
                <td class="num">{{ formatPercent(m.share_of_delta) }}</td>
              </tr>
              <tr v-if="selected.others_count">
                <td>其余 {{ selected.others_count }} 人</td>
                <td class="num">—</td>
                <td class="num">—</td>
                <td class="num">{{ formatSigned(selected.others_contribution) }}</td>
                <td class="num">—</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </section>

    <section v-if="exp.topics" class="panel" data-testid="topics">
      <h3>话题变化</h3>
      <p class="hint">按每千条可分析文本中提到该词的条数比较，数字为 {{ labelA }} → {{ labelB }}。</p>
      <AvailabilityState
        v-if="exp.topics.availability !== 'OK'"
        :status="exp.topics.availability"
        :reason="exp.topics.diagnostic_reason"
      />
      <div v-else class="term-grid">
        <div v-for="list in TERM_LISTS" :key="list.key" class="table-wrap">
          <h4>{{ list.name }}</h4>
          <p v-if="exp.topics[list.key].length === 0" class="hint">没有符合门槛的词。</p>
          <table v-else>
            <thead>
              <tr>
                <th>词</th>
                <th class="num">提及率</th>
                <th class="num">{{ labelA }}</th>
                <th class="num">{{ labelB }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in exp.topics[list.key]" :key="t.term">
                <td>{{ t.term }}</td>
                <td class="num">{{ termChange(t) }}</td>
                <td class="num">
                  <EvidenceCount
                    :count="t.count_a"
                    :label="`${t.term}，${labelA}`"
                    @open="emit('drill', 'a', `提到“${t.term}”`, { term: t.term })"
                  />
                </td>
                <td class="num">
                  <EvidenceCount
                    :count="t.count_b"
                    :label="`${t.term}，${labelB}`"
                    @open="emit('drill', 'b', `提到“${t.term}”`, { term: t.term })"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <section v-if="exp.network" class="panel" data-testid="network">
      <h3>互动变化</h3>
      <AvailabilityState
        v-if="exp.network.availability !== 'OK'"
        :status="exp.network.availability"
        :reason="exp.network.diagnostic_reason"
      />
      <div v-else class="grid-2">
        <div class="table-wrap">
          <h4>搭档</h4>
          <table>
            <thead>
              <tr>
                <th>成员</th>
                <th>变化</th>
                <th class="num">{{ labelA }}</th>
                <th class="num">{{ labelB }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="p in [...exp.network.increased_pairs, ...exp.network.decreased_pairs]"
                :key="p.member_a + p.member_b"
              >
                <td>
                  <MemberName :member="member(p.member_a)" /> 与
                  <MemberName :member="member(p.member_b)" />
                </td>
                <td>{{ PAIR_STATUS[p.status] }} {{ formatSigned(p.delta) }}</td>
                <td class="num">
                  <EvidenceCount
                    :count="p.count_a"
                    :label="`互动，${labelA}`"
                    @open="
                      emit('drill', 'a', `${nameOf(p.member_a)} 与 ${nameOf(p.member_b)}`, {
                        pair: [p.member_a, p.member_b],
                      })
                    "
                  />
                </td>
                <td class="num">
                  <EvidenceCount
                    :count="p.count_b"
                    :label="`互动，${labelB}`"
                    @open="
                      emit('drill', 'b', `${nameOf(p.member_a)} 与 ${nameOf(p.member_b)}`, {
                        pair: [p.member_a, p.member_b],
                      })
                    "
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="table-wrap">
          <h4>核心成员排名（PageRank）</h4>
          <table>
            <thead>
              <tr>
                <th>成员</th>
                <th class="num">{{ labelA }}</th>
                <th class="num">{{ labelB }}</th>
                <th>升降</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in exp.network.core_changes" :key="c.member_key">
                <td><MemberName :member="member(c.member_key)" /></td>
                <td class="num">{{ c.rank_a ?? "—" }}</td>
                <td class="num">{{ c.rank_b ?? "—" }}</td>
                <td>{{ rankMove(c.rank_change, c.rank_a, c.rank_b) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped src="./compare.css"></style>
<style scoped>
.term-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr));
  gap: 18px;
}
</style>
