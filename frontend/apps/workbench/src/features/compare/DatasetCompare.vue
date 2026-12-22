<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type CompareDatasetsResponse, type DatasetDto } from "../../shared/api/client";
import { errorText, formatNumber, formatPercent, SCOPE_LABELS } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import ComparabilityChecks from "./ComparabilityChecks.vue";
import { toCompareScope } from "./evidence";
import MetricDeltas from "./MetricDeltas.vue";
import RhythmCompare from "./RhythmCompare.vue";

const store = useWorkbenchStore();
const catalog = ref<{ group_id: string; group_name: string; datasets: DatasetDto[] }[]>([]);
const datasetA = ref("");
const datasetB = ref("");
const result = ref<CompareDatasetsResponse | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const all = computed(() => catalog.value.flatMap((g) => g.datasets));
const ready = computed(
  () => Boolean(datasetA.value && datasetB.value) && datasetA.value !== datasetB.value,
);
const nameA = computed(() => (result.value ? `A · ${sideName("side_a")}` : "A"));
const nameB = computed(() => (result.value ? `B · ${sideName("side_b")}` : "B"));

function sideName(side: "side_a" | "side_b"): string {
  const s = result.value?.[side];
  if (!s) return "";
  return result.value?.same_group ? s.dataset_name : s.group_name;
}

const CONCENTRATION = [
  { key: "top1_share", name: "发言最多的 1 人占比" },
  { key: "top3_share", name: "前 3 人占比" },
  { key: "top10_share", name: "前 10 人占比" },
  { key: "pareto_member_share", name: "贡献 80% 发言所需的人数占比" },
] as const;

async function loadCatalog(): Promise<void> {
  error.value = null;
  loading.value = true;
  try {
    const groups = await api.listGroups();
    const lists = await Promise.all(groups.map((g) => api.listDatasets(g.group_id)));
    catalog.value = groups.map((g, i) => ({
      group_id: g.group_id,
      group_name: g.group_name,
      datasets: lists[i],
    }));
    const ids = all.value.map((d) => d.dataset_id);
    datasetA.value =
      store.activeDatasetId && ids.includes(store.activeDatasetId)
        ? store.activeDatasetId
        : (ids[0] ?? "");
    const own = catalog.value.find((g) =>
      g.datasets.some((d) => d.dataset_id === datasetA.value),
    );
    // Prefer another group as the default counterpart; fall back to the same group.
    datasetB.value =
      catalog.value.find((g) => g !== own && g.datasets.length)?.datasets[0].dataset_id ??
      ids.find((id) => id !== datasetA.value) ??
      "";
  } catch (err) {
    error.value = errorText(err);
  } finally {
    loading.value = false;
  }
}

async function run(): Promise<void> {
  if (!ready.value) return;
  const current = ++seq;
  loading.value = true;
  error.value = null;
  try {
    const res = await api.compareDatasets({
      dataset_a: datasetA.value,
      dataset_b: datasetB.value,
      interaction_scope: toCompareScope(store.filters.interactionScope),
      timezone: store.filters.timezone,
    });
    if (current === seq) result.value = res;
  } catch (err) {
    if (current !== seq) return;
    result.value = null;
    error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

function retry(): void {
  void (catalog.value.length ? run() : loadCatalog());
}

watch(
  () => [datasetA.value, datasetB.value, store.filters.interactionScope, store.filters.timezone],
  () => {
    result.value = null;
    void run();
  },
);
void loadCatalog();
</script>

<template>
  <div class="stack">
    <section class="panel">
      <h3>选择两份数据集</h3>
      <div class="isolation" data-testid="isolation">
        <strong>成员身份严格隔离</strong>
        只对比群级汇总，不匹配、不合并两侧的成员，也不展示成员名单或原文。
      </div>
      <p class="hint">
        当前范围：{{ SCOPE_LABELS[toCompareScope(store.filters.interactionScope)] }}，时区
        {{ store.filters.timezone }}。
      </p>
      <div class="controls">
        <label>
          数据集 A
          <select v-model="datasetA" data-testid="dataset-a">
            <optgroup v-for="g in catalog" :key="g.group_id" :label="g.group_name">
              <option v-for="d in g.datasets" :key="d.dataset_id" :value="d.dataset_id">
                {{ d.name }}
              </option>
            </optgroup>
          </select>
        </label>
        <label>
          数据集 B
          <select v-model="datasetB" data-testid="dataset-b">
            <optgroup v-for="g in catalog" :key="g.group_id" :label="g.group_name">
              <option v-for="d in g.datasets" :key="d.dataset_id" :value="d.dataset_id">
                {{ d.name }}
              </option>
            </optgroup>
          </select>
        </label>
      </div>
      <p v-if="loading" class="hint status" role="status">正在读取…</p>
      <p v-else-if="!error && !ready" class="hint status">
        {{ all.length < 2 ? "至少需要两份数据集才能对比。" : "请选择两份不同的数据集。" }}
      </p>
    </section>

    <p v-if="error" class="banner-err" role="alert">
      {{ error }} <button type="button" @click="retry">重试</button>
    </p>

    <template v-if="result">
      <section class="panel" data-testid="sides">
        <h3>{{ result.same_group ? "同一个群的两份数据集" : "两个不同的群" }}</h3>
        <p v-if="result.same_group" class="hint">
          共有 {{ result.shared_import_count }} 份导入、{{
            (result.shared_message_count ?? 0).toLocaleString()
          }}
          条消息，时间重叠 {{ result.overlap_days }} 天。
        </p>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>项目</th><th>{{ nameA }}</th><th>{{ nameB }}</th></tr>
            </thead>
            <tbody>
              <tr>
                <td>数据集</td>
                <td>{{ result.side_a.dataset_name }}</td>
                <td>{{ result.side_b.dataset_name }}</td>
              </tr>
              <tr>
                <td>时间范围</td>
                <td>
                  {{ result.side_a.first_date ?? "无" }} 至 {{ result.side_a.last_date ?? "无" }}（{{
                    result.side_a.span_days
                  }}
                  天）
                </td>
                <td>
                  {{ result.side_b.first_date ?? "无" }} 至 {{ result.side_b.last_date ?? "无" }}（{{
                    result.side_b.span_days
                  }}
                  天）
                </td>
              </tr>
              <tr v-for="c in CONCENTRATION" :key="c.key">
                <td>{{ c.name }}</td>
                <td>{{ formatPercent(result.side_a.concentration[c.key]) }}</td>
                <td>{{ formatPercent(result.side_b.concentration[c.key]) }}</td>
              </tr>
              <tr>
                <td>发言集中度（基尼系数）</td>
                <td>{{ formatNumber(result.side_a.concentration.gini, 3) }}</td>
                <td>{{ formatNumber(result.side_b.concentration.gini, 3) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <ComparabilityChecks :checks="result.checks" label-a="A" label-b="B" />
      <MetricDeltas
        :metrics="result.metrics"
        :composition="result.composition"
        label-a="A"
        label-b="B"
      />
      <div class="grid-2">
        <RhythmCompare
          title="24 小时节奏"
          axis="hour"
          measure="share"
          :data="result.hours"
          label-a="A"
          label-b="B"
        />
        <RhythmCompare
          title="星期节奏"
          axis="weekday"
          measure="share"
          :data="result.weekdays"
          label-a="A"
          label-b="B"
        />
      </div>
    </template>
  </div>
</template>

<style scoped src="./compare.css"></style>
<style scoped>
.isolation {
  margin-bottom: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f0fdfa;
  color: #115e59;
  font-size: 13px;
}
.status {
  margin: 12px 0 0;
}
</style>
