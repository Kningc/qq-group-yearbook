<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { api, type ObservationHistoryResponse } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { FIELD_LABELS } from "../../shared/labels";
import { formatMinute } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

type Track = ObservationHistoryResponse["tracks"][number];
type Point = Track["points"][number];

const store = useWorkbenchStore();
const router = useRouter();
const onlyDifferences = ref(true);
const { data, busy, error, reload } = useDatasetQuery(
  "observations",
  () => ({ onlyDifferences: onlyDifferences.value }),
  (datasetId, p) => api.getObservationHistory(datasetId, p.onlyDifferences),
);

const MODES = {
  ordered: "名片与头衔按时间的变化",
  unordered_snapshots: "多份导入的对照（不分先后）",
  single_import: "单份导入里的名片与头衔",
} as const;

function pointText(p: Point): string {
  if (p.status === "member_not_in_export") return "未在该导出中发言";
  return p.values.length ? p.values.join(" / ") : "（空）";
}
function joined(values: string[]): string {
  return values.length ? values.join(" / ") : "（空）";
}
function member(key: string, name: string) {
  const m = data.value?.members[key];
  // The current title is one of the compared fields, so it must not decorate the name here.
  return {
    member_key: key,
    display_name: m?.display_name ?? name,
    latest_title: null,
    is_bot_confirmed: m?.is_bot_confirmed ?? false,
  };
}
</script>

<template>
  <PageSection
    :title="data ? MODES[data.mode] : '名片与头衔的变化'"
    :note="data?.disclaimer"
    data-testid="observations"
  >
    <template v-if="data" #actions>
      <el-checkbox v-model="onlyDifferences">只看有差异的成员</el-checkbox>
    </template>
    <ErrorNotice :message="error" :retry="reload" />
    <el-skeleton v-if="!data && busy" animated :rows="6" />
    <template v-if="data">
      <el-alert v-if="data.downgrade_reason" type="warning" show-icon :closable="false">
        <template #title>
          {{ data.downgrade_reason }}
          <el-button link type="primary" @click="router.push({ name: 'imports' })">去确认导出时间</el-button>
        </template>
      </el-alert>
      <p v-if="data.mode === 'single_import'" class="note">
        当前数据集只有一份导入。合并同一个群的多份导入后，可以在这里对照名片和头衔。
      </p>
      <el-empty
        v-if="!data.tracks.length"
        :description="onlyDifferences ? '各份导入之间没有名片、昵称或头衔差异' : '没有可以对照的记录'"
      />
      <el-table v-else :data="data.tracks" :row-key="(t: Track) => t.member_key + t.field_type">
        <el-table-column label="成员" min-width="140" fixed>
          <template #default="{ row }"><MemberName :member="member(row.member_key, row.display_name)" /></template>
        </el-table-column>
        <el-table-column label="字段" width="84">
          <template #default="{ row }">{{ FIELD_LABELS[row.field_type] }}</template>
        </el-table-column>
        <el-table-column v-for="(imp, i) in data.imports" :key="imp.import_id" min-width="190">
          <template #header>
            <span class="breakable">{{ imp.source_label }}</span>
            <ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
          </template>
          <template #default="{ row }">
            <span :class="{ note: row.points[i].status !== 'observed' }">{{ pointText(row.points[i]) }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="data.mode === 'ordered'" label="变化" min-width="260">
          <template #default="{ row }">
            <div v-for="(tr, i) in (row as Track).transitions" :key="i">
              {{ joined(tr.from_values) }} → {{ joined(tr.to_values) }}
              <span class="note when">
                {{ formatMinute(tr.from_observed_at_ms, store.filters.timezone) }} 至
                {{ formatMinute(tr.to_observed_at_ms, store.filters.timezone) }} 之间
              </span>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </template>
  </PageSection>
</template>

<style scoped>
.when {
  display: block;
}
</style>
