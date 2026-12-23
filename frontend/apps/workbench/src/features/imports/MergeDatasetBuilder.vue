<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type DatasetDto, type DatasetHistoryResponse } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import PageSection from "../../shared/components/PageSection.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { errorText, formatPercent } from "../../shared/labels";
import { zonedDateEndMs, zonedDateStartMs, zonedDay } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{
  editing: DatasetDto | null;
  /** Start a new dataset from this one, to take a part of its time. */
  source: DatasetDto | null;
}>();
const emit = defineEmits<{
  (e: "saved", dataset: DatasetDto, created: boolean): void;
  (e: "cancelEdit"): void;
}>();

const store = useWorkbenchStore();
const selected = ref<string[]>([]);
const name = ref("");
/** First and last day to analyse, or null for all of the time. */
const days = ref<[string, string] | null>(null);
/** Until the days are touched, an edited dataset keeps its window to the millisecond. */
const daysTouched = ref(false);
const preview = ref<DatasetHistoryResponse | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const group = computed(() => store.groups.find((g) => g.group_id === store.activeGroupId));
const groupName = computed(() => group.value?.group_name ?? "");
/** Days belong to the group, not to whatever the filter bar is set to at the moment. */
const timezone = computed(() => group.value?.timezone ?? store.filters.timezone);

const period = computed(() => {
  if (!daysTouched.value && props.editing) {
    return { start_ts_ms: props.editing.start_ts_ms, end_ts_ms: props.editing.end_ts_ms };
  }
  if (!days.value) return { start_ts_ms: null, end_ts_ms: null };
  return {
    start_ts_ms: zonedDateStartMs(days.value[0], timezone.value),
    end_ts_ms: zonedDateEndMs(days.value[1], timezone.value),
  };
});
/** First and last day that has any message in the chosen imports. */
const coverage = computed<[string, string] | null>(() => {
  const { first_ts_ms: first, last_ts_ms: last } = preview.value ?? {};
  if (!first || !last) return null;
  return [zonedDay(first, timezone.value), zonedDay(last, timezone.value)];
});
const isEmpty = computed(() => preview.value !== null && !preview.value.counts.unique_message_count);
const pickDays = (value: [string, string] | null) => {
  days.value = value;
  daysTouched.value = true;
};

const localDate = (iso: string) => new Date(`${iso}T00:00:00`);
const outside = (d: Date) =>
  coverage.value !== null && (d < localDate(coverage.value[0]) || d > localDate(coverage.value[1]));
/** Counted back from the last message, because a record usually ends before today. */
const SHORTCUTS = [
  { text: "最后 30 天", days: 30 },
  { text: "最后 90 天", days: 90 },
  { text: "最后半年", days: 182 },
  { text: "最后一年", days: 365 },
].map(({ text, days: length }) => ({
  text,
  value: () => {
    const end = coverage.value ? localDate(coverage.value[1]) : new Date();
    const start = new Date(end);
    start.setDate(start.getDate() - length + 1);
    return [start, end];
  },
}));

const FUNNEL: { key: keyof DatasetHistoryResponse["counts"]; label: string }[] = [
  { key: "input_record_count", label: "文件里的记录" },
  { key: "parsed_record_count", label: "能读懂的" },
  { key: "duplicate_record_count", label: "重复的" },
  { key: "unique_message_count", label: "去重后的消息" },
  { key: "valid_message_count", label: "发言" },
  { key: "analyzable_text_message_count", label: "有文字的" },
];

const COLUMNS = [
  { key: "source_unique_count", label: "消息" },
  { key: "exclusive_count", label: "只在这份" },
  { key: "shared_count", label: "几份都有" },
  { key: "effective_count", label: "采用这份" },
] as const;

function labelOf(importId: string): string {
  return store.imports.find((i) => i.import_id === importId)?.source_label ?? importId;
}

async function refresh(): Promise<void> {
  const current = ++seq;
  const groupId = store.activeGroupId;
  error.value = null;
  if (!groupId || selected.value.length === 0) {
    preview.value = null;
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const res = await api.previewMerge(groupId, {
      import_ids: selected.value,
      ...period.value,
    });
    if (current === seq) preview.value = res;
  } catch (err) {
    if (current !== seq) return;
    preview.value = null;
    error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

async function save(): Promise<void> {
  const groupId = store.activeGroupId;
  if (!groupId || selected.value.length === 0) return;
  saving.value = true;
  error.value = null;
  const range = days.value ?? coverage.value;
  const fallback = range ? `${groupName.value} ${range[0]} ~ ${range[1]}` : groupName.value;
  const all = period.value.start_ts_ms == null && period.value.end_ts_ms == null;
  try {
    const ds = props.editing
      ? await api.updateDataset(props.editing.dataset_id, {
          name: name.value.trim() || props.editing.name,
          import_ids: selected.value,
          ...(all ? { clear_window: true } : period.value),
        })
      : await api.createDataset({
          group_id: groupId,
          name: name.value.trim() || fallback,
          import_ids: selected.value,
          ...period.value,
        });
    const created = !props.editing;
    reset(null);
    emit("saved", ds, created);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    saving.value = false;
  }
}

/** Fill the form from a dataset; without one it starts empty. */
function reset(ds: DatasetDto | null): void {
  selected.value = ds ? [...ds.import_ids] : [];
  name.value = props.editing ? props.editing.name : "";
  daysTouched.value = false;
  days.value =
    ds?.start_ts_ms != null && ds.end_ts_ms != null
      ? [zonedDay(ds.start_ts_ms, timezone.value), zonedDay(ds.end_ts_ms, timezone.value)]
      : null;
}

watch(
  () => [props.editing, props.source],
  () => reset(props.editing ?? props.source),
);
watch(
  () => store.activeGroupId,
  () => reset(null),
);
watch(
  () => store.imports,
  (rows) => {
    // Export-time changes keep the selection but can change the effective versions.
    selected.value = selected.value.filter((id) => rows.some((r) => r.import_id === id));
  },
);
watch([selected, period], refresh, { deep: true });
</script>

<template>
  <PageSection
    :title="editing ? `编辑数据集：${editing.name}` : '新建数据集'"
    note="选要分析的导入，再选一段时间。选了几份时，重复的消息只算一次。原来的数据集不受影响。"
    data-testid="merge-builder"
  >
    <el-checkbox-group v-model="selected" class="picks">
      <el-checkbox v-for="imp in store.imports" :key="imp.import_id" :value="imp.import_id">
        <strong class="breakable">{{ imp.source_label }}</strong>
        <ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
      </el-checkbox>
    </el-checkbox-group>

    <div v-if="selected.length" class="stack period">
      <label class="labelled">
        时间段
        <el-date-picker
          :model-value="days"
          type="daterange"
          value-format="YYYY-MM-DD"
          unlink-panels
          range-separator="至"
          start-placeholder="全部时间"
          end-placeholder="全部时间"
          aria-label="时间段"
          :shortcuts="SHORTCUTS"
          :disabled-date="outside"
          @update:model-value="pickDays"
        />
      </label>
      <p v-if="coverage" class="note">这些导入的消息从 {{ coverage[0] }} 到 {{ coverage[1] }}。不选就分析全部，首尾两天都算在内。</p>
      <p v-if="editing && daysTouched" class="note">
        保存后，收藏里落在这段时间之外的片段会被移除。想保留原来的，请取消编辑，改用“截取一段时间”。
      </p>
    </div>

    <el-skeleton v-if="loading && !preview" animated :rows="3" />
    <el-alert v-if="isEmpty" type="warning" show-icon :closable="false" title="这段时间里没有消息，换一段试试" />
    <div v-else-if="preview" v-loading="loading" class="stack" data-testid="merge-preview">
      <StatRow>
        <StatTile v-for="step in FUNNEL" :key="step.key" :label="step.label" :value="(preview.counts[step.key] ?? 0).toLocaleString()" />
      </StatRow>
      <p v-if="selected.length > 1" class="note">
        {{ preview.overlapped_message_count.toLocaleString() }} 条消息出现在多份导入中，占
        {{ formatPercent(preview.overlap_rate) }}；其中
        {{ preview.conflict_message_count.toLocaleString() }} 条在各份导入里的内容不一致。
      </p>
      <p v-if="preview.window_excluded_record_count" class="note">
        另有 {{ preview.window_excluded_record_count.toLocaleString() }} 条记录在所选时间之外，没有计入以上数字。
      </p>
      <el-table v-if="selected.length > 1" :data="preview.contributions" row-key="import_id">
        <el-table-column label="导入" min-width="220">
          <template #default="{ row }">{{ labelOf(row.import_id) }}</template>
        </el-table-column>
        <el-table-column v-for="c in COLUMNS" :key="c.key" :label="c.label" align="right" min-width="90">
          <template #default="{ row }">{{ row[c.key].toLocaleString() }}</template>
        </el-table-column>
        <el-table-column label="占比" align="right" min-width="80">
          <template #default="{ row }">{{ formatPercent(row.effective_share) }}</template>
        </el-table-column>
      </el-table>
      <p v-for="o in preview.overlaps" :key="o.import_a + o.import_b" class="note">
        {{ labelOf(o.import_a) }} 与 {{ labelOf(o.import_b) }}：共有 {{ o.shared_count.toLocaleString() }} 条，占前者
        {{ formatPercent(o.share_of_a) }}、后者 {{ formatPercent(o.share_of_b) }}
      </p>
    </div>
    <ErrorNotice :message="error" :retry="refresh" />

    <div class="cluster">
      <el-input v-model="name" aria-label="数据集名称" placeholder="名称，留空就用群名和起止日期" class="name" />
      <el-button type="primary" :disabled="!selected.length || loading || isEmpty" :loading="saving" @click="save">
        {{ editing ? "保存修改" : "创建数据集" }}
      </el-button>
      <el-button v-if="editing || source" @click="emit('cancelEdit')">{{ editing ? "取消编辑" : "取消" }}</el-button>
    </div>
  </PageSection>
</template>

<style scoped>
.picks {
  display: grid;
  gap: 4px;
  font-size: inherit;
}
.picks .el-checkbox {
  height: auto;
  min-height: 34px;
  margin-right: 0;
  white-space: normal;
}
.picks .time-badge {
  margin-left: 10px;
}
.period {
  gap: 6px;
}
.period .labelled {
  max-width: 340px;
}
.name {
  width: 340px;
}
</style>
