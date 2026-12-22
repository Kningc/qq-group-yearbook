<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api } from "../../shared/api/client";
import { stackedDaily } from "../../shared/charts/theme";
import EChartBox from "../../shared/components/EChartBox.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import PickList from "../../shared/components/PickList.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import StickerImage from "../../shared/components/StickerImage.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useGroupFilters } from "../../shared/composables/useGroupFilters";
import { useMembers } from "../../shared/composables/useMembers";
import { formatNumber } from "../../shared/labels";
import { formatMinute } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

interface Line {
  item_kind: string;
  item_key: string;
  label: string;
  total_uses: number;
  unique_adopters: number;
  cross_day_recurrence_days: number;
  first_observed_ts_ms: number;
  first_observed_member_key: string;
  first_observed_msg_id: string;
  peak_date: string;
  peak_count: number;
  revived: boolean;
  daily_points?: { date: string; count: number; unique_users: number }[];
  propagation_edges?: { from_member: string; to_member: string; msg_id: string }[];
}
type Kind = "memes" | "topics" | "stickers";

const store = useWorkbenchStore();
const filters = useGroupFilters();
const { data, busy, error, reload } = useDatasetQuery(
  "timelines",
  () => ({ ...filters(), kind: "all" }),
  api.getTimelines,
);
const member = useMembers(() => data.value?.members);
const kind = ref<Kind>("memes");
const chosen = ref<string | null>(null);

const lines = computed(() => (data.value?.[kind.value] ?? []) as unknown as Line[]);
const line = computed(() => lines.value.find((l) => l.item_key === chosen.value) ?? lines.value[0] ?? null);
const chosenKey = computed({
  get: () => line.value?.item_key ?? null,
  set: (key) => (chosen.value = key),
});
const kinds = computed(() => [
  { value: "memes", label: `短梗 ${data.value?.memes?.length ?? 0}` },
  { value: "topics", label: `话题词 ${data.value?.topics?.length ?? 0}` },
  { value: "stickers", label: `贴纸 ${data.value?.stickers?.length ?? 0}` },
]);
const option = computed(() => {
  const points = line.value?.daily_points ?? [];
  return stackedDaily(
    points.map((p) => p.date),
    { name: "出现次数", data: points.map((p) => p.count) },
    { name: "使用人数", data: points.map((p) => p.unique_users) },
    points.findIndex((p) => p.date === line.value?.peak_date),
  );
});
watch(kind, () => (chosen.value = null));
</script>

<template>
  <ErrorNotice :message="error" :retry="reload" />
  <template v-if="!data && busy">
    <p class="note">正在整理传播过程，消息多时第一次要等几秒。</p>
    <el-skeleton animated :rows="10" />
  </template>
  <template v-else-if="data">
    <div class="cluster">
      <el-segmented v-model="kind" :options="kinds" aria-label="类型" />
      <p class="note">{{ data.disclaimer }}</p>
    </div>
    <div v-if="line" class="list-detail">
      <PickList :id="(l) => l.item_key" v-model="chosenKey" :items="lines" label="传播的内容">
        <template #default="{ item }">
          <span class="entry">
            <StickerImage v-if="item.item_kind === 'sticker'" :md5="item.item_key" :alt="item.label" :size="44" />
            <span>
              <strong>{{ item.label }}</strong><br>
              <span class="note">{{ formatNumber(item.total_uses) }} 次，{{ item.unique_adopters }} 人用过</span>
            </span>
          </span>
        </template>
      </PickList>
      <PageSection :title="line.label" :note="line.revived ? '沉寂一段时间后又流行起来。' : null">
        <template #actions>
          <el-button @click="store.openMessageContext(line.first_observed_msg_id, `“${line.label}”第一次出现`)">
            看第一次出现的现场
          </el-button>
        </template>
        <StickerImage v-if="line.item_kind === 'sticker'" :md5="line.item_key" :alt="line.label" :size="160" />
        <StatRow>
          <StatTile label="一共出现" :value="`${formatNumber(line.total_uses)} 次`" :note="`分布在 ${line.cross_day_recurrence_days} 天`" />
          <StatTile label="用过的人" :value="`${line.unique_adopters} 人`" />
          <StatTile
            label="记录里第一次"
            :value="formatMinute(line.first_observed_ts_ms, store.filters.timezone).slice(0, 10)"
            :note="member(line.first_observed_member_key).display_name"
          />
          <StatTile label="最火的一天" :value="`${line.peak_count} 次`" :note="line.peak_date" />
        </StatRow>
        <EChartBox v-if="line.daily_points?.length" :option="option" height="280px" label="每天出现的次数和人数" />
        <div v-if="line.propagation_edges?.length" class="stack">
          <h3 class="subhead">怎么传开的</h3>
          <p class="note">按每个人第一次使用的先后排列。</p>
          <ol class="plain-list plain-list--ruled" data-testid="spread-path">
            <li v-for="(e, i) in line.propagation_edges.slice(0, 20)" :key="i" class="cluster cluster--between step">
              <span>
                <MemberName :member="member(e.from_member)" plain /> → <MemberName :member="member(e.to_member)" plain />
              </span>
              <el-button link type="primary" @click="store.openMessageContext(e.msg_id, `“${line.label}”传到这里`)">
                看现场
              </el-button>
            </li>
          </ol>
        </div>
      </PageSection>
    </div>
    <el-empty v-else description="没有在多人之间传开的内容" />
  </template>
</template>

<style scoped>
.entry {
  display: flex;
  align-items: center;
  gap: 10px;
}
.plain-list--ruled > .step {
  padding: 6px 0;
}
</style>
