<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type DatasetDto, type DatasetHistoryResponse } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import PageSection from "../../shared/components/PageSection.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { errorText, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{ editing: DatasetDto | null }>();
const emit = defineEmits<{
  (e: "saved", dataset: DatasetDto, created: boolean): void;
  (e: "cancelEdit"): void;
}>();

const store = useWorkbenchStore();
const selected = ref<string[]>([]);
const name = ref("");
const preview = ref<DatasetHistoryResponse | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const groupName = computed(
  () => store.groups.find((g) => g.group_id === store.activeGroupId)?.group_name ?? "",
);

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
  preview.value = null;
  if (!groupId || selected.value.length === 0) {
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const res = await api.previewMerge(groupId, {
      import_ids: selected.value,
      start_ts_ms: props.editing?.start_ts_ms,
      end_ts_ms: props.editing?.end_ts_ms,
    });
    if (current === seq) preview.value = res;
  } catch (err) {
    if (current === seq) error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

async function save(): Promise<void> {
  const groupId = store.activeGroupId;
  if (!groupId || selected.value.length === 0) return;
  saving.value = true;
  error.value = null;
  const fallback = `合并数据集（${selected.value.length} 份导入）`;
  try {
    const ds = props.editing
      ? await api.updateDataset(props.editing.dataset_id, {
          name: name.value.trim() || props.editing.name,
          import_ids: selected.value,
        })
      : await api.createDataset({
          group_id: groupId,
          name: name.value.trim() || fallback,
          import_ids: selected.value,
        });
    const created = !props.editing;
    selected.value = [];
    name.value = "";
    emit("saved", ds, created);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    saving.value = false;
  }
}

watch(
  () => props.editing,
  (ds) => {
    selected.value = ds ? [...ds.import_ids] : [];
    name.value = ds?.name ?? "";
  },
);
watch(
  () => store.activeGroupId,
  () => {
    selected.value = [];
    name.value = "";
  },
);
watch(
  () => store.imports,
  (rows) => {
    // Export-time changes keep the selection but can change the effective versions.
    selected.value = selected.value.filter((id) => rows.some((r) => r.import_id === id));
  },
);
watch(selected, refresh, { deep: true });
</script>

<template>
  <PageSection
    :title="editing ? `编辑数据集：${editing.name}` : '合并多份导入'"
    :note="`把“${groupName}”的几份导出合成一个数据集，重复的消息只算一次。不同群的记录不能合并。`"
    data-testid="merge-builder"
  >
    <el-checkbox-group v-model="selected" class="picks">
      <el-checkbox v-for="imp in store.imports" :key="imp.import_id" :value="imp.import_id">
        <strong class="breakable">{{ imp.source_label }}</strong>
        <ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
      </el-checkbox>
    </el-checkbox-group>

    <el-skeleton v-if="loading" animated :rows="3" />
    <div v-if="preview" class="stack" data-testid="merge-preview">
      <StatRow>
        <StatTile v-for="step in FUNNEL" :key="step.key" :label="step.label" :value="(preview.counts[step.key] ?? 0).toLocaleString()" />
      </StatRow>
      <p class="note">
        {{ preview.overlapped_message_count.toLocaleString() }} 条消息出现在多份导入中，占
        {{ formatPercent(preview.overlap_rate) }}；其中
        {{ preview.conflict_message_count.toLocaleString() }} 条在各份导入里的内容不一致。
        <template v-if="preview.window_excluded_record_count">
          另有 {{ preview.window_excluded_record_count.toLocaleString() }}
          条记录在数据集时间范围之外，没有计入以上数字。
        </template>
      </p>
      <el-table :data="preview.contributions" row-key="import_id">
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
      <el-input v-model="name" aria-label="合并后的名称" placeholder="名称（可留空）" class="name" />
      <el-button type="primary" :disabled="!selected.length || loading" :loading="saving" @click="save">
        {{ editing ? "保存修改" : `创建数据集（${selected.length}）` }}
      </el-button>
      <el-button v-if="editing" @click="emit('cancelEdit')">取消编辑</el-button>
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
.name {
  width: 280px;
}
</style>
