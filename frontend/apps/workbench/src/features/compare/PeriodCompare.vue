<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  api,
  type ComparePeriodsRequest,
  type ComparePeriodsResponse,
  type PeriodOptionsResponse,
} from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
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
  { id: "adjacent_months", name: "相邻两个月" },
  { id: "adjacent_weeks", name: "相邻两周" },
  { id: "custom", name: "自己选" },
];
const A = "前一段";
const B = "后一段";

const store = useWorkbenchStore();
const options = ref<PeriodOptionsResponse | null>(null);
const result = ref<ComparePeriodsResponse | null>(null);
const preset = ref<Preset>("halves");
const month = ref("");
const week = ref("");
const custom = reactive({ a: [] as string[], b: [] as string[] });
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
const customReady = computed(() => custom.a.length === 2 && custom.b.length === 2);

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
    req.period_a = { start_date: custom.a[0], end_date: custom.a[1] };
    req.period_b = { start_date: custom.b[0], end_date: custom.b[1] };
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
    custom.a = res.coverage_start ? [res.coverage_start, res.coverage_start] : [];
    custom.b = res.coverage_end ? [res.coverage_end, res.coverage_end] : [];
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
watch(
  () => store.filters.interactionScope,
  () => {
    result.value = null;
    void run();
  },
);
</script>

<template>
  <div class="page-stack">
    <PageSection title="选两个时段">
      <div class="cluster cluster--end">
        <el-radio-group :model-value="preset" aria-label="时段" @change="choose($event as Preset)">
          <el-radio-button
            v-for="p in PRESETS"
            :key="p.id"
            :value="p.id"
            :disabled="!available(p.id)"
            :title="options && !available(p.id) ? '记录里没有两个相邻的完整周期' : undefined"
          >
            {{ p.name }}
          </el-radio-button>
        </el-radio-group>
        <el-select v-if="preset === 'adjacent_months'" v-model="month" aria-label="对比月份" class="pick" @change="run">
          <el-option v-for="m in months" :key="m" :value="m" :label="`${previousMonth(m)} 与 ${m}`" />
        </el-select>
        <el-select v-if="preset === 'adjacent_weeks'" v-model="week" aria-label="对比周" class="pick" @change="run">
          <el-option v-for="w in weeks" :key="w" :value="w" :label="`${dayBefore(w, 7)} 与 ${w} 开始的一周`" />
        </el-select>
      </div>
      <form v-if="preset === 'custom'" class="cluster cluster--end" @submit.prevent="run">
        <label class="labelled">
          {{ A }}
          <el-date-picker v-model="custom.a" type="daterange" value-format="YYYY-MM-DD" unlink-panels range-separator="至" :clearable="false" :aria-label="A" />
        </label>
        <label class="labelled">
          {{ B }}
          <el-date-picker v-model="custom.b" type="daterange" value-format="YYYY-MM-DD" unlink-panels range-separator="至" :clearable="false" :aria-label="B" />
        </label>
        <el-button native-type="submit" type="primary" :disabled="!customReady" :loading="loading">开始对比</el-button>
      </form>
      <dl v-if="result" class="ranges" data-testid="ranges">
        <div v-for="(p, name) in { [A]: result.period_a, [B]: result.period_b }" :key="name">
          <dt>{{ name }}</dt>
          <dd>
            {{ p.start_date }} 至 {{ p.end_date }}
            <span class="note">共 {{ p.calendar_days }} 天，{{ p.active_days }} 天有发言</span>
          </dd>
        </div>
      </dl>
      <p v-if="options && !options.coverage_start" class="note">这份数据集里没有发言。</p>
    </PageSection>

    <ErrorNotice :message="error" :retry="retry" />
    <el-skeleton v-if="loading && !result" animated :rows="8" />

    <template v-if="result">
      <ComparabilityChecks :checks="result.checks" :label-a="A" :label-b="B" />
      <MetricDeltas :metrics="result.metrics" :composition="result.composition" :label-a="A" :label-b="B" />
      <AiReadButton v-if="aiRequest" :request="aiRequest" label="用 AI 解读两期变化" />
      <ChangeExplanation :result="result" :label-a="A" :label-b="B" @drill="drill" />
      <div class="columns">
        <RhythmCompare
          title="一天里的变化"
          axis="hour"
          :data="result.hours"
          :label-a="A"
          :label-b="B"
          drillable
          @drill="(h, side) => drill(side, `${h}:00 至 ${h}:59`, { hour: h })"
        />
        <RhythmCompare
          title="一周里的变化"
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

<style scoped>
.pick {
  width: 260px;
}
.ranges {
  display: grid;
  gap: 4px;
  margin: 0;
}
.ranges div {
  display: flex;
  gap: 12px;
}
.ranges dt {
  color: var(--ink-3);
}
.ranges dd {
  margin: 0;
}
.ranges .note {
  margin-left: 8px;
}
</style>
