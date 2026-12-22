<script setup lang="ts">
import { computed } from "vue";
import type { CompositionDeltaDto, MetricDeltaDto } from "../../shared/api/client";
import {
  formatNumber,
  formatPercent,
  formatSigned,
  formatSignedPercent,
} from "../../shared/labels";

const props = defineProps<{
  metrics: MetricDeltaDto[];
  composition: CompositionDeltaDto[];
  labelA: string;
  labelB: string;
}>();

const HEADLINE = ["valid_message_count", "calendar_daily_avg", "speaker_count", "per_capita"];
const UNIT_SUFFIX: Record<string, string> = {
  per_day: "（每天）",
  per_member: "（每人）",
  per_100: "（每百条发言）",
};
const headline = computed(() =>
  HEADLINE.flatMap((k) => props.metrics.filter((m) => m.key === k)),
);

function show(m: MetricDeltaDto, value: number | null | undefined): string {
  return m.unit === "ratio" ? formatPercent(value) : formatNumber(value);
}
function delta(m: MetricDeltaDto): string {
  if (m.delta === null || m.delta === undefined) return "—";
  return m.unit === "ratio" ? `${formatSigned(m.delta * 100, 1)} 个百分点` : formatSigned(m.delta);
}
function pct(m: MetricDeltaDto): string {
  if (m.pct_reason === "BASE_ZERO") return `${props.labelA}为 0，不计算`;
  if (m.pct_reason) return "不适用";
  return formatSignedPercent(m.pct_change);
}
</script>

<template>
  <section class="panel">
    <h3>规模与结构</h3>
    <div class="cards">
      <div v-for="m in headline" :key="m.key" class="card" :data-metric="m.key">
        <span class="card__label">{{ m.label }}</span>
        <strong>{{ show(m, m.value_b) }}</strong>
        <span class="card__sub">{{ labelA }} {{ show(m, m.value_a) }}</span>
        <span class="card__sub">
          {{ delta(m) }}<template v-if="m.delta !== null">（{{ pct(m) }}）</template>
        </span>
      </div>
    </div>
    <div class="grid-2">
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>指标</th>
              <th class="num">{{ labelA }}</th>
              <th class="num">{{ labelB }}</th>
              <th class="num">差值</th>
              <th class="num">变化</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in metrics" :key="m.key">
              <td>{{ m.label }}{{ UNIT_SUFFIX[m.unit] ?? "" }}</td>
              <td class="num">{{ show(m, m.value_a) }}</td>
              <td class="num">{{ show(m, m.value_b) }}</td>
              <td class="num">{{ delta(m) }}</td>
              <td class="num">{{ pct(m) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>消息构成</th>
              <th class="num">{{ labelA }}</th>
              <th class="num">{{ labelB }}</th>
              <th class="num">占比变化</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in composition" :key="c.key">
              <td>{{ c.label }}</td>
              <td class="num">{{ c.count_a.toLocaleString() }} · {{ formatPercent(c.share_a) }}</td>
              <td class="num">{{ c.count_b.toLocaleString() }} · {{ formatPercent(c.share_b) }}</td>
              <td class="num">
                {{
                  c.delta_share === null || c.delta_share === undefined
                    ? "—"
                    : `${formatSigned(c.delta_share * 100, 1)} 个百分点`
                }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<style scoped src="./compare.css"></style>
<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.card {
  display: grid;
  gap: 2px;
  padding: 12px;
  border-radius: 10px;
  background: #f8fafc;
}
.card strong {
  font-size: 24px;
}
.card__label,
.card__sub {
  font-size: 12px;
  color: #475569;
}
</style>
