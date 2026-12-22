<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  api,
  type ComparePeriodsRequest,
  type ComparePeriodsResponse,
  type PeriodOptionsResponse,
} from "../../shared/api/client";
import { errorText, SCOPE_LABELS } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import AiReadButton from "../../shared/ai/AiReadButton.vue";
import ChangeExplanation from "./ChangeExplanation.vue";
import ComparabilityChecks from "./ComparabilityChecks.vue";
import { toCompareScope, type EvidenceFilter } from "./evidence";
import MetricDeltas from "./MetricDeltas.vue";
import RhythmCompare from "./RhythmCompare.vue";

type Preset = NonNullable<ComparePeriodsRequest["preset"]>;

const PRESETS: { id: Preset; name: string }[] = [
  { id: "halves", name: "前后半期" },
  { id: "adjacent_months", name: "相邻自然月" },
  { id: "adjacent_weeks", name: "相邻自然周" },
  { id: "custom", name: "自定义" },
];
const A = "基期";
const B = "对比期";

const store = useWorkbenchStore();
const options = ref<PeriodOptionsResponse | null>(null);
const result = ref<ComparePeriodsResponse | null>(null);
const preset = ref<Preset>("halves");
const month = ref("");
const week = ref("");
const custom = reactive({ a0: "", a1: "", b0: "", b1: "" });
const loading = ref(false);
const error = ref<string | null>(null);
let seq = 0;

function dayBefore(iso: string, days: number): string {
  return new Date(Date.parse(`${iso}T00:00:00Z`) - days * 86_400_000).toISOString().slice(0, 10);
}
function previousMonth(value: string): string {
  return dayBefore(`${value}-01`, 1).slice(0, 7);
}
/** A period can anchor a comparison only when the one right before it is complete too. */
const months = computed(() => {
  const all = options.value?.complete_months ?? [];
  return all.filter((m) => all.includes(previousMonth(m)));
});
const weeks = computed(() => {
  const all = options.value?.complete_weeks ?? [];
  return all.filter((w) => all.includes(dayBefore(w, 7)));
});
const customReady = computed(() => Object.values(custom).every(Boolean));

function available(id: Preset): boolean {
  return Boolean(options.value?.available_presets.includes(id));
}

function buildRequest(datasetId: string): ComparePeriodsRequest {
  const req: ComparePeriodsRequest = {
    dataset_id: datasetId,
    preset: preset.value,
    interaction_scope: toCompareScope(store.filters.interactionScope),
    timezone: store.filters.timezone,
  };
  if (preset.value === "adjacent_months") req.anchor = month.value;
  if (preset.value === "adjacent_weeks") req.anchor = week.value;
  if (preset.value === "custom") {
    req.period_a = { start_date: custom.a0, end_date: custom.a1 };
    req.period_b = { start_date: custom.b0, end_date: custom.b1 };
  }
  return req;
}

/** The reading must cover exactly the two periods on screen, so it repeats their dates. */
const aiRequest = computed(() => {
  const res = result.value;
  if (!res) return null;
  const range = (p: ComparePeriodsResponse["period_a"]) => ({
    start_date: p.start_date,
    end_date: p.end_date,
  });
  return {
    target: "compare" as const,
    preset: "custom" as const,
    period_a: range(res.period_a),
    period_b: range(res.period_b),
    interaction_scope: res.interaction_scope,
    timezone: res.timezone,
  };
});

async function run(): Promise<void> {
  const datasetId = store.activeDatasetId;
  if (!datasetId || (preset.value === "custom" && !customReady.value)) return;
  const current = ++seq;
  loading.value = true;
  error.value = null;
  try {
    const res = await api.comparePeriods(buildRequest(datasetId));
    if (current === seq) result.value = res;
  } catch (err) {
    if (current !== seq) return;
    result.value = null;
    error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

async function loadOptions(): Promise<void> {
  const datasetId = store.activeDatasetId;
  const current = ++seq;
  options.value = null;
  result.value = null;
  error.value = null;
  if (!datasetId) return;
  loading.value = true;
  try {
    const res = await api.getPeriodOptions(datasetId, store.filters.timezone);
    if (current !== seq) return;
    options.value = res;
    month.value = months.value.at(-1) ?? "";
    week.value = weeks.value.at(-1) ?? "";
    custom.a0 = custom.a1 = res.coverage_start ?? "";
    custom.b0 = custom.b1 = res.coverage_end ?? "";
    if (!res.available_presets.includes(preset.value)) preset.value = "halves";
    loading.value = false;
    if (available(preset.value)) await run();
  } catch (err) {
    if (current !== seq) return;
    error.value = errorText(err);
    loading.value = false;
  }
}

function choose(id: Preset): void {
  preset.value = id;
  if (id === "custom") {
    // Never leave another preset's numbers next to the custom date inputs.
    seq += 1;
    loading.value = false;
    result.value = null;
    error.value = null;
    return;
  }
  void run();
}

function retry(): void {
  void (options.value ? run() : loadOptions());
}

function drill(side: "a" | "b", label: string, filter: EvidenceFilter): void {
  const res = result.value;
  if (!res) return;
  const period = side === "a" ? res.period_a : res.period_b;
  void store.openEvidence(`${label} · ${side === "a" ? A : B}`, {
    dataset_id: res.dataset_id,
    start_ts_ms: period.start_ts_ms,
    end_ts_ms: period.end_ts_ms,
    interaction_scope: toCompareScope(res.interaction_scope),
    timezone: res.timezone,
    ...filter,
  });
}

watch(() => [store.activeDatasetId, store.filters.timezone], loadOptions, { immediate: true });
watch(() => store.filters.interactionScope, run);
</script>

<template>
  <div class="stack">
    <section class="panel">
      <h3>选择两期</h3>
      <p class="hint">
        当前范围：{{ SCOPE_LABELS[toCompareScope(store.filters.interactionScope)] }}，时区
        {{ store.filters.timezone }}。顶部的成员、消息类型和日期筛选不参与对比。
      </p>
      <div class="controls">
        <button
          v-for="p in PRESETS"
          :key="p.id"
          type="button"
          :class="{ 'btn-primary': preset === p.id }"
          :aria-pressed="preset === p.id"
          :disabled="!available(p.id)"
          :title="options && !available(p.id) ? '记录中没有两个相邻的完整周期' : undefined"
          @click="choose(p.id)"
        >
          {{ p.name }}
        </button>
        <label v-if="preset === 'adjacent_months'">
          对比月份
          <select v-model="month" @change="run">
            <option v-for="m in months" :key="m" :value="m">{{ previousMonth(m) }} 与 {{ m }}</option>
          </select>
        </label>
        <label v-if="preset === 'adjacent_weeks'">
          对比周（周一开始）
          <select v-model="week" @change="run">
            <option v-for="w in weeks" :key="w" :value="w">{{ dayBefore(w, 7) }} 与 {{ w }}</option>
          </select>
        </label>
      </div>
      <form v-if="preset === 'custom'" class="controls custom" @submit.prevent="run">
        <label>{{ A }}开始<input v-model="custom.a0" type="date" required></label>
        <label>{{ A }}结束<input v-model="custom.a1" type="date" required></label>
        <label>{{ B }}开始<input v-model="custom.b0" type="date" required></label>
        <label>{{ B }}结束<input v-model="custom.b1" type="date" required></label>
        <button type="submit" class="btn-primary" :disabled="!customReady || loading">开始对比</button>
      </form>
      <p v-if="result" class="range" data-testid="ranges">
        {{ A }} {{ result.period_a.start_date }} 至 {{ result.period_a.end_date }}（{{
          result.period_a.calendar_days
        }}
        天，{{ result.period_a.active_days }} 天有发言）<br>
        {{ B }} {{ result.period_b.start_date }} 至 {{ result.period_b.end_date }}（{{
          result.period_b.calendar_days
        }}
        天，{{ result.period_b.active_days }} 天有发言）
      </p>
      <p v-if="loading" class="hint" role="status">正在对比…</p>
      <p v-if="options && !options.coverage_start" class="hint">这份数据集没有有效发言。</p>
    </section>

    <p v-if="error" class="banner-err" role="alert">
      {{ error }} <button type="button" @click="retry">重试</button>
    </p>

    <template v-if="result">
      <ComparabilityChecks :checks="result.checks" :label-a="A" :label-b="B" />
      <MetricDeltas
        :metrics="result.metrics"
        :composition="result.composition"
        :label-a="A"
        :label-b="B"
      />
      <section v-if="aiRequest" class="panel">
        <AiReadButton :request="aiRequest" label="用 AI 解读两期变化" />
      </section>
      <ChangeExplanation :result="result" :label-a="A" :label-b="B" @drill="drill" />
      <div class="grid-2">
        <RhythmCompare
          title="24 小时节奏"
          axis="hour"
          :data="result.hours"
          :label-a="A"
          :label-b="B"
          drillable
          @drill="(h, side) => drill(side, `${h}:00 至 ${h}:59`, { hour: h })"
        />
        <RhythmCompare
          title="星期节奏"
          axis="weekday"
          :data="result.weekdays"
          :label-a="A"
          :label-b="B"
          drillable
          @drill="(d, side) => drill(side, `星期${'一二三四五六日'[d]}`, { weekday: d })"
        />
      </div>
    </template>
  </div>
</template>

<style scoped src="./compare.css"></style>
<style scoped>
.custom,
.range {
  margin-top: 12px;
}
.range {
  margin-bottom: 0;
  font-size: 13px;
  line-height: 1.7;
}
</style>
