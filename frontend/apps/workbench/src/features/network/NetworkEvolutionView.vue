<script setup lang="ts">
import cytoscape, { type Core } from "cytoscape";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  api,
  type NetworkEvolutionResponse,
  type NetworkViewResponse,
  type PairComparisonResponse,
} from "../../shared/api/client";
import AiReadButton from "../../shared/ai/AiReadButton.vue";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import type { ChartOption } from "../../shared/charts/echarts";
import { networkLayout, nodeSize } from "../../shared/charts/network";
import EChartBox from "../../shared/components/EChartBox.vue";
import MemberName from "../../shared/components/MemberName.vue";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

interface GraphNodeRow {
  member_key: string;
  in_degree: number;
  out_degree: number;
  weighted_in_degree: number;
  weighted_out_degree: number;
  pagerank: number;
  betweenness: number;
  closeness: number;
  clustering: number;
  community_id: number | null;
  is_isolated: boolean;
}

interface GraphEdgeRow {
  source: string;
  target: string;
  weight: number;
  directed?: boolean;
  sample_msg_ids?: string[];
}

const COMMUNITY_COLORS = [
  "#0f766e",
  "#2563eb",
  "#d97706",
  "#9333ea",
  "#e11d48",
  "#059669",
  "#4f46e5",
  "#0284c7",
];

const store = useWorkbenchStore();
const subTab = ref<"graph" | "evolution" | "pairs">("graph");
const layer = ref<"merged" | "at" | "reply" | "mutual" | "repeat" | "lexical_sim">("merged");
const layoutName = ref<"cose" | "circle" | "concentric" | "breadthfirst">("cose");
const minWeight = ref(1);

const loading = ref(false);
const localError = ref<string | null>(null);
const netData = ref<NetworkViewResponse | null>(null);
const evoData = ref<NetworkEvolutionResponse | null>(null);
const selectedEvoPeriodIdx = ref(0);

const pairMemberA = ref<string>("");
const pairMemberB = ref<string>("");
const pairData = ref<PairComparisonResponse | null>(null);
const pairLoading = ref(false);
const exportStatus = ref<string | null>(null);

const cyContainer = ref<HTMLElement | null>(null);
let cyInstance: Core | null = null;
let loadSeq = 0;
let pairSeq = 0;

function memberLookup(mk: string) {
  return (
    netData.value?.members?.[mk] ??
    evoData.value?.members?.[mk] ??
    pairData.value?.members?.[mk] ??
    store.memberMap[mk] ?? {
      member_key: mk,
      display_name: mk,
      latest_title: null,
      is_bot_confirmed: false,
    }
  );
}

function safeName(mk: string): string {
  return memberLookup(mk).display_name;
}

const graphNodes = computed(() => (netData.value?.nodes ?? []) as unknown as GraphNodeRow[]);
const viewEdges = computed(() => (netData.value?.view_edges ?? []) as unknown as GraphEdgeRow[]);
const summary = computed(() => (netData.value?.summary ?? {}) as Record<string, number>);

function destroyCy(): void {
  if (cyInstance) {
    cyInstance.destroy();
    cyInstance = null;
  }
}

function renderCytoscape(): void {
  const el = cyContainer.value;
  if (!el || !netData.value) return;
  destroyCy();

  const elements: cytoscape.ElementDefinition[] = [];
  const volume = (n: GraphNodeRow) => n.weighted_in_degree + n.weighted_out_degree;
  const maxVolume = Math.max(1, ...graphNodes.value.map(volume));
  const maxWeight = Math.max(2, ...viewEdges.value.map((e) => e.weight));
  for (const nd of graphNodes.value) {
    const cid = nd.community_id;
    const color =
      cid === null || cid === undefined
        ? "#94a3b8"
        : COMMUNITY_COLORS[cid % COMMUNITY_COLORS.length];
    elements.push({
      data: {
        id: nd.member_key,
        label: safeName(nd.member_key),
        color,
        size: nodeSize(volume(nd), maxVolume),
      },
    });
  }
  for (let i = 0; i < viewEdges.value.length; i += 1) {
    const e = viewEdges.value[i];
    elements.push({
      data: {
        id: `e_${i}`,
        source: e.source,
        target: e.target,
        weight: e.weight,
        // Numbers on every edge would bury the names, so only the strongest carry one.
        label: e.weight >= maxWeight / 4 ? String(e.weight) : "",
        directed: e.directed !== false ? "triangle" : "none",
      },
    });
  }

  try {
    cyInstance = cytoscape({
      container: el,
      elements,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "background-color": "data(color)",
            width: "data(size)",
            height: "data(size)",
            "font-size": 11,
            color: "#0f172a",
            "text-valign": "bottom",
            "text-margin-y": 4,
          },
        },
        {
          selector: "edge",
          style: {
            width: `mapData(weight, 1, ${maxWeight}, 0.8, 7)`,
            "line-color": "#94a3b8",
            "line-opacity": 0.55,
            "target-arrow-color": "#64748b",
            "target-arrow-shape": "data(directed)" as "triangle" | "none",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": 9,
            color: "#475569",
          },
        },
      ],
      layout: networkLayout(layoutName.value),
    });
    cyInstance.on("tap", "edge", (evt) => {
      const src = String(evt.target.data("source"));
      const tgt = String(evt.target.data("target"));
      void openPairDrilldown(src, tgt);
    });
  } catch {
    // Graceful no-op in headless DOM environments without canvas
    cyInstance = null;
  }
}

async function loadNetwork(): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId) {
    netData.value = null;
    evoData.value = null;
    pairData.value = null;
    destroyCy();
    return;
  }
  const seq = ++loadSeq;
  loading.value = true;
  localError.value = null;
  try {
    const fp = store.activeFilterParams();
    const effectiveMin = layer.value === "lexical_sim" ? Math.min(minWeight.value, 0.15) : minWeight.value;
    const [netRes, evoRes] = await Promise.all([
      api.getNetwork(dsId, {
        interaction_scope: fp.interaction_scope,
        layer: layer.value,
        min_weight: effectiveMin,
        start_ts_ms: fp.start_ts_ms,
        end_ts_ms: fp.end_ts_ms,
        timezone: fp.timezone,
      }),
      api.getNetworkEvolution(dsId, {
        interaction_scope: fp.interaction_scope,
        start_ts_ms: fp.start_ts_ms,
        end_ts_ms: fp.end_ts_ms,
        timezone: fp.timezone,
      }),
    ]);
    if (seq !== loadSeq || store.activeDatasetId !== dsId) return;
    netData.value = netRes;
    evoData.value = evoRes;
    selectedEvoPeriodIdx.value = Math.max(0, (evoRes.periods?.length ?? 1) - 1);

    const nodes = (netRes.nodes ?? []) as unknown as GraphNodeRow[];
    const nodeKeys = new Set(nodes.map((n) => n.member_key));
    if (
      !pairMemberA.value ||
      !pairMemberB.value ||
      !nodeKeys.has(pairMemberA.value) ||
      !nodeKeys.has(pairMemberB.value)
    ) {
      if (nodes.length >= 2) {
        pairMemberA.value = nodes[0].member_key;
        pairMemberB.value = nodes[1].member_key;
      } else {
        pairMemberA.value = "";
        pairMemberB.value = "";
      }
    }
    await nextTick();
    if (seq !== loadSeq || store.activeDatasetId !== dsId) return;
    if (subTab.value === "graph") {
      renderCytoscape();
    } else if (subTab.value === "pairs" && pairMemberA.value && pairMemberB.value) {
      void loadPairComparison();
    }
  } catch (err) {
    if (seq !== loadSeq) return;
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function openPairDrilldown(m1: string, m2: string): Promise<void> {
  pairMemberA.value = m1;
  pairMemberB.value = m2;
  subTab.value = "pairs";
  await loadPairComparison();
}

function pairFilters() {
  const { interaction_scope, start_ts_ms, end_ts_ms, timezone } = store.activeFilterParams();
  return { interaction_scope, start_ts_ms, end_ts_ms, timezone };
}

async function loadPairComparison(): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId || !pairMemberA.value || !pairMemberB.value || pairMemberA.value === pairMemberB.value) {
    pairData.value = null;
    return;
  }
  const seq = ++pairSeq;
  pairLoading.value = true;
  localError.value = null;
  try {
    const fp = store.activeFilterParams();
    const res = await api.getPairComparison(dsId, pairMemberA.value, pairMemberB.value, {
      interaction_scope: fp.interaction_scope,
      start_ts_ms: fp.start_ts_ms,
      end_ts_ms: fp.end_ts_ms,
      timezone: fp.timezone,
    });
    if (seq !== pairSeq || store.activeDatasetId !== dsId) return;
    pairData.value = res;
  } catch (err) {
    if (seq !== pairSeq || store.activeDatasetId !== dsId) return;
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === pairSeq) pairLoading.value = false;
  }
}

function exportHighResPng(): void {
  if (!store.activeDatasetId) return;
  const filename = `network_${store.activeDatasetId}_${store.filters.interactionScope}_${layer.value}.png`;
  if (!cyInstance) {
    exportStatus.value = `已准备导出超清图谱（3x PNG）：${filename}`;
    return;
  }
  try {
    const dataUrl = cyInstance.png({ full: true, scale: 3, bg: "#ffffff" });
    const a = document.createElement("a");
    a.href = dataUrl;
    a.download = filename;
    a.click();
    exportStatus.value = `已导出 3x 超清关系网 PNG：${filename}`;
  } catch {
    exportStatus.value = `当前环境不支持 Canvas 导出，建议在桌面浏览器导出：${filename}`;
  }
}

watch(
  () => [
    store.activeDatasetId,
    store.filters.interactionScope,
    store.filters.timezone,
    store.filters.startDate,
    store.filters.endDate,
    layer.value,
    minWeight.value,
  ],
  (nextVals, prevVals) => {
    const datasetChanged = !prevVals || nextVals[0] !== prevVals[0];
    const filterChanged =
      datasetChanged ||
      nextVals[1] !== prevVals[1] ||
      nextVals[2] !== prevVals[2] ||
      nextVals[3] !== prevVals[3] ||
      nextVals[4] !== prevVals[4];
    if (filterChanged) {
      pairSeq += 1;
      pairData.value = null;
      pairLoading.value = false;
      exportStatus.value = null;
    }
    if (datasetChanged) {
      netData.value = null;
      evoData.value = null;
      pairMemberA.value = "";
      pairMemberB.value = "";
      destroyCy();
    }
    void loadNetwork();
  },
  { immediate: true },
);

watch(layoutName, () => {
  if (subTab.value === "graph") renderCytoscape();
});

watch(subTab, async (tab) => {
  if (tab === "graph") {
    await nextTick();
    renderCytoscape();
  } else if (tab === "pairs" && !pairData.value) {
    void loadPairComparison();
  }
});

onBeforeUnmount(() => {
  destroyCy();
});

const evoPeriods = computed(() => (evoData.value?.periods ?? []) as Record<string, unknown>[]);
const activeEvoPeriod = computed(() => evoPeriods.value[selectedEvoPeriodIdx.value] ?? null);
const activeEvoCoreMembers = computed(
  () =>
    ((activeEvoPeriod.value?.core_members ?? []) as { member_key: string; pagerank: number }[]),
);
const activeEvoTopPairs = computed(
  () =>
    ((activeEvoPeriod.value?.top_pairs ?? []) as {
      member_a: string;
      member_b: string;
      weight: number;
    }[]),
);

/** Period name, with the covered days when the records do not span the whole month. */
function periodLabel(p: Record<string, unknown>): string {
  return p.is_complete === false ? `${p.period}（仅 ${p.covered_days} 天）` : String(p.period);
}

const evoChartOption = computed<ChartOption | null>(() => {
  const trajs = (evoData.value?.pair_trajectories ?? []) as {
    member_a: string;
    member_b: string;
    points: { period: string; weight: number; per_day: number }[];
  }[];
  if (!trajs.length || !evoPeriods.value.length) return null;
  return {
    tooltip: { trigger: "axis", valueFormatter: (v) => `日均 ${formatNumber(Number(v))} 次` },
    legend: { top: 0, type: "scroll" },
    grid: { left: 45, right: 20, top: 62, bottom: 32 },
    xAxis: { type: "category", data: evoPeriods.value.map(periodLabel) },
    yAxis: { type: "value", name: "日均互动次数" },
    series: trajs.slice(0, 6).map((t) => ({
      name: `${safeName(t.member_a)} ↔ ${safeName(t.member_b)}`,
      type: "line",
      data: t.points.map((pt) => pt.per_day),
    })),
  };
});

function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "-";
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} 秒`;
  return `${(ms / 60_000).toFixed(1)} 分钟`;
}
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <div class="subnav">
      <button type="button" :class="{ active: subTab === 'graph' }" @click="subTab = 'graph'">
        三范围关系图谱
      </button>
      <button
        type="button"
        :class="{ active: subTab === 'evolution' }"
        @click="subTab = 'evolution'"
      >
        月度关系演化
      </button>
      <button type="button" :class="{ active: subTab === 'pairs' }" @click="subTab = 'pairs'">
        两人搭档对比
      </button>
    </div>

    <div v-if="localError" class="err-banner">{{ localError }}</div>
    <div v-if="loading" class="muted">正在计算全图中心性与 Louvain 社群（seed=42）…</div>

    <!-- 1. Graph -->
    <template v-if="subTab === 'graph' && netData">
      <section class="panel">
        <div class="toolbar">
          <label>
            图层
            <select v-model="layer">
              <option value="merged">合并明确互动 (merged)</option>
              <option value="at">@ 提及图 (at)</option>
              <option value="reply">引用回复图 (reply)</option>
              <option value="mutual">双向互惠图 (mutual)</option>
              <option value="repeat">共同复读图 (repeat)</option>
              <option value="lexical_sim">独立用词相似图 (lexical_sim)</option>
            </select>
          </label>
          <label>
            布局
            <select v-model="layoutName">
              <option value="cose">力导向 (COSE)</option>
              <option value="circle">环形 (Circle)</option>
              <option value="concentric">同心圆 (Concentric)</option>
              <option value="breadthfirst">层级 (Breadthfirst)</option>
            </select>
          </label>
          <label v-if="layer !== 'lexical_sim'">
            视图边权门槛 ≥ {{ minWeight }}
            <input v-model.number="minWeight" type="range" min="1" max="15" step="1">
          </label>
          <button type="button" class="btn-primary" @click="exportHighResPng">
            导出超清关系网 PNG (3x)
          </button>
        </div>

        <p v-if="exportStatus" class="ok-banner">{{ exportStatus }}</p>
        <p class="muted">
          范围：<strong>{{ netData.scope }}</strong>（四分对账：all={{ netData.partition?.all ?? 0 }}
          = human={{ netData.partition?.human_only ?? 0 }} + bot_human={{
            netData.partition?.bot_human ?? 0
          }}
          + bot_bot={{ netData.partition?.bot_bot ?? 0 }}）｜视图展示边
          {{ viewEdges.length }}/{{ netData.total_layer_edges }}（视图筛边与换布局绝不改变下方全图指标）
        </p>

        <div class="kpi-strip">
          <div class="kpi"><span>发言节点（含 0 度）</span><strong>{{ summary.node_count ?? 0 }}</strong></div>
          <div class="kpi"><span>孤立节点</span><strong>{{ summary.isolated_node_count ?? 0 }}</strong></div>
          <div class="kpi"><span>全图密度</span><strong>{{ formatNumber(summary.density ?? 0, 3) }}</strong></div>
          <div class="kpi"><span>平均聚类系数</span><strong>{{ formatNumber(summary.avg_clustering ?? 0, 3) }}</strong></div>
          <div class="kpi"><span>闭合三角</span><strong>{{ summary.closed_triangles ?? 0 }}</strong></div>
          <div class="kpi"><span>双向互惠率</span><strong>{{ formatPercent(summary.reciprocity ?? 0) }}</strong></div>
          <div class="kpi"><span>Louvain 社群</span><strong>{{ summary.community_count ?? 0 }}</strong></div>
        </div>

        <AvailabilityState
          v-if="netData.availability !== 'OK'"
          :status="netData.availability"
          :reason="netData.diagnostic_reason"
        />

        <div ref="cyContainer" class="cy-canvas" aria-label="互动关系网络图" />
      </section>

      <section class="grid-2">
        <div class="panel">
          <h4>全图中心性榜（PageRank / 介数 / 接近 / 社群）</h4>
          <table class="data-table">
            <thead>
              <tr>
                <th>成员</th>
                <th>入/出权</th>
                <th>PageRank</th>
                <th>介数</th>
                <th>社群</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="n in graphNodes.slice(0, 15)" :key="n.member_key">
                <td><MemberName :member="memberLookup(n.member_key)" /></td>
                <td>{{ n.weighted_in_degree }} / {{ n.weighted_out_degree }}</td>
                <td>{{ n.pagerank.toFixed(4) }}</td>
                <td>{{ n.betweenness.toFixed(4) }}</td>
                <td>{{ n.community_id === null ? "孤立" : `C${n.community_id}` }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="panel">
          <h4>当前图层边明细（点击任一边下钻双向原文与搭档对比）</h4>
          <table class="data-table">
            <thead>
              <tr>
                <th>起点 → 终点</th>
                <th>权重</th>
                <th>下钻</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in viewEdges.slice(0, 15)" :key="`${e.source}-${e.target}`">
                <td>
                  <MemberName :member="memberLookup(e.source)" />
                  {{ e.directed === false ? " ↔ " : " → " }}
                  <MemberName :member="memberLookup(e.target)" />
                </td>
                <td>{{ e.weight }}</td>
                <td>
                  <button
                    type="button"
                    class="link-btn"
                    @click="openPairDrilldown(e.source, e.target)"
                  >
                    双向明细
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- 2. Evolution -->
    <template v-else-if="subTab === 'evolution' && evoData">
      <section class="panel">
        <h3>群聊关系演化（{{ evoData.granularity === "monthly" ? "按月" : "按等长时间段" }}）</h3>
        <p v-if="(evoData.touched_months ?? []).length" class="muted">
          数据涉及 {{ (evoData.touched_months ?? []).join("、") }}。
          <template v-if="evoData.granularity === 'monthly'">
            曲线按日均次数比较，没有覆盖整月的月份会注明实际天数。
          </template>
          <template v-else-if="evoData.window_days">
            完整的月份不足 2 个，改为每 {{ evoData.window_days }} 天一段。<template
              v-if="evoData.excluded_partial_days"
            >
              最后 {{ evoData.excluded_partial_days }} 天不满一段，没有计入。
            </template>
          </template>
        </p>
        <AvailabilityState
          v-if="evoData.availability !== 'OK'"
          :status="evoData.availability"
          :reason="evoData.diagnostic_reason"
        />
        <template v-else>
          <EChartBox v-if="evoChartOption" :option="evoChartOption" height="270px" />
          <div class="timeline-bar">
            <button
              v-for="(p, idx) in evoPeriods"
              :key="String(p.period)"
              type="button"
              :class="{ active: idx === selectedEvoPeriodIdx }"
              @click="selectedEvoPeriodIdx = idx"
            >
              {{ periodLabel(p) }} · {{ p.total_weight }} 次互动 · {{ p.community_count }} 个社群
            </button>
          </div>
          <div v-if="activeEvoPeriod" class="grid-2">
            <div>
              <h4>{{ activeEvoPeriod.period }} 核心成员 Top</h4>
              <ul class="simple-list">
                <li v-for="cm in activeEvoCoreMembers" :key="cm.member_key">
                  <MemberName :member="memberLookup(cm.member_key)" />
                  <span>PR={{ cm.pagerank.toFixed(4) }}</span>
                </li>
              </ul>
            </div>
            <div>
              <h4>{{ activeEvoPeriod.period }} 高频搭档</h4>
              <ul class="simple-list">
                <li v-for="tp in activeEvoTopPairs" :key="`${tp.member_a}-${tp.member_b}`">
                  <span>
                    <MemberName :member="memberLookup(tp.member_a)" /> ↔
                    <MemberName :member="memberLookup(tp.member_b)" />
                  </span>
                  <strong>{{ tp.weight }} 次</strong>
                </li>
              </ul>
            </div>
          </div>
        </template>
      </section>
    </template>

    <!-- 3. Pair Comparison -->
    <template v-else-if="subTab === 'pairs'">
      <section class="panel">
        <h3>两人搭档深度对比</h3>
        <div class="toolbar">
          <select v-model="pairMemberA">
            <option v-for="n in graphNodes" :key="n.member_key" :value="n.member_key">
              {{ safeName(n.member_key) }}
            </option>
          </select>
          <span>↔</span>
          <select v-model="pairMemberB">
            <option v-for="n in graphNodes" :key="n.member_key" :value="n.member_key">
              {{ safeName(n.member_key) }}
            </option>
          </select>
          <button type="button" class="btn-primary" :disabled="pairLoading" @click="loadPairComparison">
            {{ pairLoading ? "对比中…" : "对比搭档" }}
          </button>
        </div>

        <template v-if="pairData">
          <div class="kpi-strip">
            <div class="kpi">
              <span>总明确互动</span><strong>{{ pairData.total_interactions }}</strong>
            </div>
            <div class="kpi">
              <span>{{ safeName(pairData.member_a) }} → {{ safeName(pairData.member_b) }}</span>
              <strong>{{ pairData.a_to_b.total }}（@{{ pairData.a_to_b.at }} / 引{{ pairData.a_to_b.reply }}）</strong>
            </div>
            <div class="kpi">
              <span>{{ safeName(pairData.member_b) }} → {{ safeName(pairData.member_a) }}</span>
              <strong>{{ pairData.b_to_a.total }}（@{{ pairData.b_to_a.at }} / 引{{ pairData.b_to_a.reply }}）</strong>
            </div>
            <div class="kpi">
              <span>互惠均衡度</span><strong>{{ pairData.reciprocity_balance }}</strong>
            </div>
            <div class="kpi">
              <span>A 回复 B 时延中位</span>
              <strong>{{ formatMs(pairData.latency_a_replies_b.median_ms as number | null) }}</strong>
            </div>
            <div class="kpi">
              <span>B 回复 A 时延中位</span>
              <strong>{{ formatMs(pairData.latency_b_replies_a.median_ms as number | null) }}</strong>
            </div>
          </div>

          <AiReadButton
            :request="{
              target: 'pair',
              member_a: pairData.member_a,
              member_b: pairData.member_b,
              ...pairFilters(),
            }"
            label="用 AI 解读这对搭档"
          />

          <div v-if="(pairData.shared_topics ?? []).length" class="shared-topics">
            <h4>共同话题词</h4>
            <div class="chips">
              <span
                v-for="t in (pairData.shared_topics ?? [])"
                :key="String(t.term)"
                class="chip"
              >
                {{ t.term }} ({{ t.member_a_tf }} / {{ t.member_b_tf }})
              </span>
            </div>
          </div>

          <h4>代表双向互动原文明细（{{ (pairData.representative_messages ?? []).length }} 条）</h4>
          <ul class="msg-list">
            <li v-for="m in (pairData.representative_messages ?? [])" :key="m.msg_id">
              <div class="msg-head">
                <strong>{{ m.sender_display_name }}</strong>
                <button
                  type="button"
                  class="link-btn"
                  @click="store.openMessageContext(m.msg_id, '搭档互动上下文')"
                >
                  展开前后文
                </button>
              </div>
              <p>{{ m.rendered_text || m.clean_text }}</p>
            </li>
          </ul>
        </template>
      </section>
    </template>
  </div>
</template>

<style scoped>
.view-stack {
  display: grid;
  gap: 16px;
}
.subnav,
.timeline-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.subnav button,
.timeline-bar button {
  padding: 7px 12px;
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
}
.subnav button.active,
.timeline-bar button.active {
  background: #0f766e;
  color: #fff;
  border-color: #0f766e;
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 10px;
  font-size: 13px;
}
.toolbar select {
  height: 32px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
}
.btn-primary {
  height: 32px;
  padding: 0 12px;
  border: 0;
  border-radius: 8px;
  background: #0f766e;
  color: #fff;
  cursor: pointer;
  font-size: 13px;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(145px, 1fr));
  gap: 8px;
  margin: 12px 0;
}
.kpi {
  background: #f8fafc;
  border-radius: 8px;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.kpi span {
  font-size: 11px;
  color: #64748b;
}
.kpi strong {
  font-size: 15px;
}
.cy-canvas {
  width: 100%;
  height: 560px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #fcfcfd;
}
.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
@media (max-width: 960px) {
  .grid-2 {
    grid-template-columns: 1fr;
  }
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th,
.data-table td {
  text-align: left;
  padding: 7px 8px;
  border-bottom: 1px solid #e2e8f0;
}
.link-btn {
  border: 1px solid #0f766e;
  color: #0f766e;
  background: #f0fdfa;
  border-radius: 6px;
  padding: 3px 8px;
  font-size: 12px;
  cursor: pointer;
}
.simple-list,
.msg-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 6px;
}
.simple-list li {
  display: flex;
  justify-content: space-between;
  padding: 6px 8px;
  background: #f8fafc;
  border-radius: 6px;
  font-size: 13px;
}
.msg-list li {
  padding: 8px 10px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 13px;
}
.msg-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
}
.chip {
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  color: #115e59;
  border-radius: 999px;
  padding: 3px 9px;
  font-size: 12px;
}
.err-banner {
  padding: 10px 12px;
  background: #fee2e2;
  color: #991b1b;
  border-radius: 8px;
}
.ok-banner {
  padding: 8px 12px;
  background: #dcfce7;
  color: #166534;
  border-radius: 8px;
  font-size: 12px;
}
.muted,
.empty {
  color: #64748b;
  font-size: 13px;
}
</style>
