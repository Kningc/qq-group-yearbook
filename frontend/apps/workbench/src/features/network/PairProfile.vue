<script setup lang="ts">
import { computed } from "vue";
import AiReadButton from "../../shared/ai/AiReadButton.vue";
import { api } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MessageItem from "../../shared/components/MessageItem.vue";
import PageSection from "../../shared/components/PageSection.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useGroupFilters } from "../../shared/composables/useGroupFilters";

const props = defineProps<{ people: string[] }>();
const pair = defineModel<[string, string] | null>("pair", { required: true });

const filters = useGroupFilters();
/** Until someone is picked, show the two members who talk to each other the most. */
const suggestion = useDatasetQuery(
  "network",
  () => ({ ...filters(), layer: "merged", min_weight: 1 }),
  api.getNetwork,
  { enabled: () => !pair.value },
);
const active = computed<[string, string] | null>(() => {
  if (pair.value) return pair.value;
  const edges = (suggestion.data.value?.view_edges ?? []) as unknown as {
    source: string;
    target: string;
    weight: number;
  }[];
  const top = edges.reduce<(typeof edges)[number] | null>(
    (best, e) => (!best || e.weight > best.weight ? e : best),
    null,
  );
  return top && [top.source, top.target];
});
const different = computed(() => Boolean(active.value && active.value[0] !== active.value[1]));

const { data, busy, error, reload } = useDatasetQuery(
  "pair",
  () => ({ pair: active.value, ...filters() }),
  (datasetId, { pair: chosen, ...rest }) =>
    api.getPairComparison(datasetId, chosen![0], chosen![1], rest),
  { enabled: () => different.value },
);
const member = useMembers(() => data.value?.members);
const name = (key: string) => member(key).display_name;
const nameA = computed(() => (data.value ? name(data.value.member_a) : ""));
const nameB = computed(() => (data.value ? name(data.value.member_b) : ""));

function pick(side: 0 | 1, key: string): void {
  const next: [string, string] = [...(active.value ?? ["", ""])];
  next[side] = key;
  pair.value = next;
}
function latency(raw: unknown): string {
  if (raw === null || raw === undefined) return "没有引用过";
  const ms = Number(raw);
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} 秒`;
  if (ms < 3_600_000) return `${(ms / 60_000).toFixed(1)} 分钟`;
  return `${(ms / 3_600_000).toFixed(1)} 小时`;
}
const split = (d: { at?: number; reply?: number }) =>
  `@ ${formatNumber(d.at ?? 0)} 次，引用 ${formatNumber(d.reply ?? 0)} 次`;
</script>

<template>
  <div class="page-stack">
    <div class="cluster picks">
      <el-select
        v-for="side in [0, 1] as const"
        :key="side"
        :model-value="active?.[side]"
        filterable
        placeholder="选择成员"
        :aria-label="side ? '第二个人' : '第一个人'"
        @update:model-value="pick(side, $event)"
      >
        <el-option v-for="key in props.people" :key="key" :value="key" :label="name(key)" />
      </el-select>
    </div>
    <ErrorNotice :message="error ?? suggestion.error.value" :retry="error ? reload : suggestion.reload" />
    <el-skeleton v-if="!data && (busy || suggestion.busy.value)" animated :rows="8" />
    <el-empty v-else-if="!active" description="这个范围内没有两个人互动过" />
    <el-empty v-else-if="!different" description="请选择两个不同的人" />
    <template v-else-if="data">
      <PageSection :title="`${nameA} 和 ${nameB}`">
        <template #actions>
          <AiReadButton
            :request="{ target: 'pair', member_a: data.member_a, member_b: data.member_b, ...filters() }"
            label="用 AI 解读这对搭档"
          />
        </template>
        <StatRow>
          <StatTile
            label="一共互动"
            :value="`${formatNumber(data.total_interactions)} 次`"
            :note="`均衡度 ${formatPercent(data.reciprocity_balance, 0)}`"
          />
          <StatTile :label="`${nameA} 找 ${nameB}`" :value="`${formatNumber(data.a_to_b.total)} 次`" :note="split(data.a_to_b)" />
          <StatTile :label="`${nameB} 找 ${nameA}`" :value="`${formatNumber(data.b_to_a.total)} 次`" :note="split(data.b_to_a)" />
          <StatTile :label="`${nameA} 通常多久回`" :value="latency(data.latency_a_replies_b.median_ms)" note="引用回复的中位数" />
          <StatTile :label="`${nameB} 通常多久回`" :value="latency(data.latency_b_replies_a.median_ms)" note="引用回复的中位数" />
        </StatRow>
      </PageSection>

      <PageSection
        v-if="data.shared_topics?.length"
        title="都爱聊的词"
        :note="`数字依次是 ${nameA} 和 ${nameB} 说过的次数。`"
      >
        <div class="cluster">
          <el-tag v-for="t in data.shared_topics" :key="String(t.term)" size="large" type="info" effect="plain" disable-transitions>
            {{ t.term }}<span class="note counts">{{ t.member_a_tf }} / {{ t.member_b_tf }}</span>
          </el-tag>
        </div>
      </PageSection>

      <PageSection v-if="data.representative_messages?.length" title="他们互相说过的话" note="挑出的几条代表，点“前后文”看当时在聊什么。">
        <div>
          <MessageItem v-for="m in data.representative_messages" :key="m.msg_id" :message="m" />
        </div>
      </PageSection>
    </template>
  </div>
</template>

<style scoped>
.picks .el-select {
  width: 220px;
}
.counts {
  margin-left: 6px;
}
</style>
