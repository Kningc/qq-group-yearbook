<script setup lang="ts">
import { ref, watch } from "vue";
import { api, type ObservationHistoryResponse } from "../../shared/api/client";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import MemberName from "../../shared/components/MemberName.vue";
import { errorText, FIELD_LABELS } from "../../shared/labels";
import { formatTs } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

type Point = ObservationHistoryResponse["tracks"][number]["points"][number];

const store = useWorkbenchStore();
const data = ref<ObservationHistoryResponse | null>(null);
const onlyDifferences = ref(true);
const loading = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const MODES = {
  ordered: "按导出时间排序的变更轨迹",
  unordered_snapshots: "多份导入的快照对照（不分先后）",
  single_import: "单份导入的快照",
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

async function load(): Promise<void> {
  const datasetId = store.activeDatasetId;
  const current = ++seq;
  data.value = null;
  error.value = null;
  if (!datasetId) return;
  loading.value = true;
  try {
    const res = await api.getObservationHistory(datasetId, onlyDifferences.value);
    if (current === seq) data.value = res;
  } catch (err) {
    if (current === seq) error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

watch(() => [store.activeDatasetId, onlyDifferences.value], load, { immediate: true });
</script>

<template>
  <section class="panel" data-testid="observations">
    <h3>{{ data ? MODES[data.mode] : "名片与头衔观测" }}</h3>
    <p v-if="loading" class="hint" role="status">正在读取观测…</p>
    <p v-if="error" class="banner-err" role="alert">
      {{ error }} <button type="button" @click="load">重试</button>
    </p>
    <template v-if="data">
      <p class="hint">{{ data.disclaimer }}</p>
      <div v-if="data.downgrade_reason" class="downgrade">
        <span>{{ data.downgrade_reason }}</span>
        <button type="button" @click="store.activeTab = 'imports'">去确认导出时间</button>
      </div>
      <p v-if="data.mode === 'single_import'" class="hint">
        当前数据集只有一份导入。合并同群的多份导入后，可以在这里对照名片和头衔。
      </p>
      <label class="only"><input v-model="onlyDifferences" type="checkbox"> 只看有差异的成员</label>
      <p v-if="data.tracks.length === 0" class="hint">
        {{ onlyDifferences ? "各份导入之间没有名片、昵称或头衔差异。" : "没有可对照的观测。" }}
      </p>
      <div v-else class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>成员</th>
              <th>字段</th>
              <th v-for="imp in data.imports" :key="imp.import_id">
                {{ imp.source_label }}<br>
                <ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
              </th>
              <th v-if="data.mode === 'ordered'">变更观测</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in data.tracks" :key="t.member_key + t.field_type">
              <td><MemberName :member="member(t.member_key, t.display_name)" /></td>
              <td>{{ FIELD_LABELS[t.field_type] }}</td>
              <td
                v-for="p in t.points"
                :key="p.import_id"
                :class="{ absent: p.status !== 'observed' }"
              >
                {{ pointText(p) }}
              </td>
              <td v-if="data.mode === 'ordered'">
                <p v-for="(tr, i) in t.transitions" :key="i" class="move">
                  {{ formatTs(tr.from_observed_at_ms, store.filters.timezone) }} 至
                  {{ formatTs(tr.to_observed_at_ms, store.filters.timezone) }} 之间：{{
                    joined(tr.from_values)
                  }}
                  → {{ joined(tr.to_values) }}
                </p>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<style scoped src="./compare.css"></style>
<style scoped>
.downgrade {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fffbeb;
  color: #78350f;
  font-size: 13px;
}
.only {
  display: inline-flex;
  gap: 6px;
  margin-bottom: 10px;
  font-size: 13px;
}
.absent {
  color: #64748b;
}
.move {
  margin: 0;
}
</style>
