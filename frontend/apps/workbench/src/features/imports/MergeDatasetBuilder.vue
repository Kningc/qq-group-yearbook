<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type DatasetDto, type DatasetHistoryResponse } from "../../shared/api/client";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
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
  { key: "input_record_count", label: "输入记录" },
  { key: "parsed_record_count", label: "成功解析" },
  { key: "duplicate_record_count", label: "重复记录" },
  { key: "unique_message_count", label: "去重后消息" },
  { key: "valid_message_count", label: "有效发言" },
  { key: "analyzable_text_message_count", label: "可分析文本" },
];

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
  <section class="panel" data-testid="merge-builder">
    <h3>{{ editing ? `编辑数据集：${editing.name}` : "合并数据集" }}</h3>
    <p class="hint">
      只列出“{{ groupName }}”的导入，不同群的记录不能合并。重复的消息只计一次。
    </p>
    <ul class="picks">
      <li v-for="imp in store.imports" :key="imp.import_id">
        <label>
          <input v-model="selected" type="checkbox" :value="imp.import_id">
          <strong>{{ imp.source_label }}</strong>
          <ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
        </label>
      </li>
    </ul>

    <p v-if="loading" class="hint">正在计算合并结果…</p>
    <div v-if="preview" data-testid="merge-preview">
      <dl class="funnel">
        <div v-for="step in FUNNEL" :key="step.key">
          <dt>{{ step.label }}</dt>
          <dd>{{ (preview.counts[step.key] ?? 0).toLocaleString() }}</dd>
        </div>
      </dl>
      <p class="hint">
        {{ preview.overlapped_message_count.toLocaleString() }} 条消息出现在多份导入中，重叠率
        {{ formatPercent(preview.overlap_rate) }}；其中
        {{ preview.conflict_message_count.toLocaleString() }} 条在各份导入里的内容不一致。
        <template v-if="preview.window_excluded_record_count">
          另有 {{ preview.window_excluded_record_count.toLocaleString() }}
          条记录在数据集时间窗之外，未计入以上数字。
        </template>
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>导入</th>
              <th>消息</th>
              <th>独有</th>
              <th>共有</th>
              <th>采用版本</th>
              <th>贡献占比</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in preview.contributions" :key="c.import_id">
              <td>{{ labelOf(c.import_id) }}</td>
              <td>{{ c.source_unique_count.toLocaleString() }}</td>
              <td>{{ c.exclusive_count.toLocaleString() }}</td>
              <td>{{ c.shared_count.toLocaleString() }}</td>
              <td>{{ c.effective_count.toLocaleString() }}</td>
              <td>{{ formatPercent(c.effective_share) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul v-if="preview.overlaps.length" class="overlaps">
        <li v-for="o in preview.overlaps" :key="o.import_a + o.import_b">
          {{ labelOf(o.import_a) }} 与 {{ labelOf(o.import_b) }}：共有
          {{ o.shared_count.toLocaleString() }} 条，占前者 {{ formatPercent(o.share_of_a) }}、后者
          {{ formatPercent(o.share_of_b) }}
        </li>
      </ul>
    </div>
    <p v-if="error" class="banner-err" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>

    <div class="save-row">
      <input v-model="name" type="text" aria-label="数据集名称" placeholder="数据集名称（可留空）">
      <button
        type="button"
        class="btn-primary"
        :disabled="selected.length === 0 || saving || loading"
        @click="save"
      >
        {{ editing ? "保存修改" : `创建数据集（${selected.length}）` }}
      </button>
      <button v-if="editing" type="button" @click="emit('cancelEdit')">取消编辑</button>
    </div>
  </section>
</template>

<style scoped src="./imports.css"></style>
<style scoped>
.picks,
.overlaps {
  display: grid;
  gap: 6px;
  margin: 0 0 12px;
  padding: 0;
  list-style: none;
  font-size: 13px;
}
.picks label {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f8fafc;
}
.funnel {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 8px;
  margin: 0 0 10px;
}
.funnel dt {
  font-size: 12px;
  color: #64748b;
}
.funnel dd {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}
.save-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.save-row input {
  flex: 1 1 220px;
}
</style>
