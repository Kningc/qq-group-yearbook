<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type MetricEnvelopeDto } from "../../shared/api/client";
import MemberName from "../../shared/components/MemberName.vue";
import { useWorkbenchStore } from "../../stores/workbench";

interface PersonRow {
  rank: number;
  member_key: string;
  valid_message_count: number;
  analyzable_text_count: number;
  total_chars: number;
  avg_chars_per_analyzable: number;
  active_days: number;
  span_calendar_days: number;
  longest_streak_days: number;
  image_count: number;
  sticker_count: number;
  interactions_sent: number;
  interactions_recv: number;
  peak_hour: number;
  night_share: number;
  latest_title: string | null;
  is_bot_confirmed: boolean;
}

const store = useWorkbenchStore();
const selectedKey = ref<string | null>(null);
const habitEnv = ref<MetricEnvelopeDto | null>(null);
const cardEnv = ref<MetricEnvelopeDto | null>(null);
const trajectoryEnv = ref<MetricEnvelopeDto | null>(null);
let habitSeq = 0;

interface HabitMemberRow {
  member_key: string;
  eligible: boolean;
  reason: string | null;
  terms: { term: string; z_score: number; member_tf: number }[];
}

interface BehaviorCardRow {
  member_key: string;
  code: string;
  has_boundary_tie: boolean;
  axes: Record<
    string,
    { letter: string; value: number; median: number; is_boundary_tie: boolean; formula: string }
  >;
}

interface TrajectoryLaneRow {
  member_key: string;
  status_zh: string;
  first_date: string;
  last_date: string;
  active_days: number;
  max_gap_days: number;
  weekly_counts: number[];
}

watch(
  () => [
    store.activeDatasetId,
    store.filters.interactionScope,
    store.filters.timezone,
    store.filters.startDate,
    store.filters.endDate,
  ],
  async () => {
    const dsId = store.activeDatasetId;
    if (!dsId) {
      habitEnv.value = null;
      cardEnv.value = null;
      trajectoryEnv.value = null;
      return;
    }
    const seq = ++habitSeq;
    try {
      const fp = { ...store.activeFilterParams(), include_local_assets: false };
      const [wResp, pResp, lResp] = await Promise.all([
        api.getMetrics(dsId, "word", fp),
        api.getMetrics(dsId, "play", fp),
        api.getMetrics(dsId, "life", fp),
      ]);
      if (seq !== habitSeq || store.activeDatasetId !== dsId) return;
      habitEnv.value = wResp.metrics["word.habit"] ?? null;
      cardEnv.value = pResp.metrics["play.behavior_card"] ?? null;
      trajectoryEnv.value = lResp.metrics["life.trajectory"] ?? null;
    } catch {
      if (seq === habitSeq) {
        habitEnv.value = null;
        cardEnv.value = null;
        trajectoryEnv.value = null;
      }
    }
  },
  { immediate: true },
);

const selectedHabit = computed<HabitMemberRow | null>(() => {
  const mk = selectedProfile.value?.member_key;
  const members = (habitEnv.value?.data?.members ?? []) as HabitMemberRow[];
  return mk ? (members.find((m) => m.member_key === mk) ?? null) : null;
});

const selectedBehaviorCard = computed<BehaviorCardRow | null>(() => {
  const mk = selectedProfile.value?.member_key;
  const cards = (cardEnv.value?.data?.cards ?? []) as BehaviorCardRow[];
  return mk ? (cards.find((c) => c.member_key === mk) ?? null) : null;
});

const trajectoryLanes = computed(
  () => ((trajectoryEnv.value?.data?.lanes ?? []) as TrajectoryLaneRow[]),
);

const personData = computed(
  () => (store.metrics["person.profiles"]?.data ?? null) as Record<string, unknown> | null,
);
const profiles = computed(() => (personData.value?.profiles ?? []) as PersonRow[]);
const titleSnapshot = computed(
  () =>
    (personData.value?.title_snapshot ?? null) as {
      holder_count: number;
      unique_title_count: number;
      holders: {
        member_key: string;
        latest_title: string;
        valid_message_count: number;
        active_days: number;
      }[];
      disclaimer: string;
    } | null,
);

const selectedProfile = computed(
  () => profiles.value.find((p) => p.member_key === selectedKey.value) ?? profiles.value[0] ?? null,
);

function memberLookup(mk: string) {
  return (
    store.memberMap[mk] ?? {
      member_key: mk,
      display_name: mk,
      latest_title: null,
      is_bot_confirmed: false,
    }
  );
}

function drillMember(mk: string): void {
  const m = memberLookup(mk);
  void store.openWindowDrilldown(`${m.display_name} 的发言原文`, { member_keys: [mk] });
}
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <section class="split-layout">
      <div class="panel">
        <h3>发言成员榜（{{ profiles.length }} 人）</h3>
        <table class="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>成员（含头衔快照）</th>
              <th>有效发言</th>
              <th>活跃日</th>
              <th>最长连签</th>
              <th>互动 发/收</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in profiles"
              :key="p.member_key"
              :class="{ selected: selectedProfile?.member_key === p.member_key }"
              @click="selectedKey = p.member_key"
            >
              <td>{{ p.rank }}</td>
              <td><MemberName :member="memberLookup(p.member_key)" /></td>
              <td>{{ p.valid_message_count.toLocaleString() }}</td>
              <td>{{ p.active_days }}</td>
              <td>{{ p.longest_streak_days }} 天</td>
              <td>{{ p.interactions_sent }} / {{ p.interactions_recv }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="selectedProfile" class="panel">
        <div class="profile-head">
          <h3><MemberName :member="memberLookup(selectedProfile.member_key)" /></h3>
          <button type="button" @click="drillMember(selectedProfile.member_key)">
            下钻查看该成员原文
          </button>
        </div>
        <div class="mini-kpis">
          <div class="mini-kpi">
            <span>有效发言</span><strong>{{ selectedProfile.valid_message_count }}</strong>
          </div>
          <div class="mini-kpi">
            <span>可分析文本</span><strong>{{ selectedProfile.analyzable_text_count }}</strong>
          </div>
          <div class="mini-kpi">
            <span>文本均长</span><strong>{{ selectedProfile.avg_chars_per_analyzable }} 字</strong>
          </div>
          <div class="mini-kpi">
            <span>活跃跨度</span>
            <strong>{{ selectedProfile.active_days }} / {{ selectedProfile.span_calendar_days }} 天</strong>
          </div>
          <div class="mini-kpi">
            <span>最长连签</span><strong>{{ selectedProfile.longest_streak_days }} 天</strong>
          </div>
          <div class="mini-kpi">
            <span>高峰时段</span><strong>{{ selectedProfile.peak_hour }}:00</strong>
          </div>
          <div class="mini-kpi">
            <span>深夜占比</span><strong>{{ Math.round(selectedProfile.night_share * 100) }}%</strong>
          </div>
          <div class="mini-kpi">
            <span>图片 / 贴纸</span>
            <strong>{{ selectedProfile.image_count }} / {{ selectedProfile.sticker_count }}</strong>
          </div>
        </div>

        <div class="fp-box">
          <h4>个人词汇指纹（Log-Odds · 门槛 ≥30 条文本）</h4>
          <div v-if="selectedHabit?.eligible && selectedHabit.terms.length" class="fp-tags">
            <span v-for="t in selectedHabit.terms" :key="t.term" class="fp-tag">
              {{ t.term }} <small :title="`统计强度 z=${t.z_score}`">{{ t.member_tf }} 次</small>
            </span>
          </div>
          <p v-else class="disclaimer">
            {{ selectedHabit?.reason ?? "样本不足或暂未计算个人词汇指纹。" }}
          </p>
        </div>

        <div class="fp-box">
          <h4>去测评化群聊行为四字母卡（群内相对中位数分位）</h4>
          <template v-if="selectedBehaviorCard">
            <div class="card-code">
              <strong>{{ selectedBehaviorCard.code }}</strong>
              <small v-if="selectedBehaviorCard.has_boundary_tie">含中位数并列边界轴</small>
            </div>
            <div class="axes-grid">
              <div v-for="(ax, key) in selectedBehaviorCard.axes" :key="key" class="axis-chip">
                <strong>{{ key }}: {{ ax.letter }}</strong>
                <small>值 {{ ax.value }} / 中位 {{ ax.median }}</small>
              </div>
            </div>
            <p class="disclaimer">{{ String(cardEnv?.data?.disclaimer ?? "") }}</p>
          </template>
          <p v-else class="disclaimer">
            {{ cardEnv?.diagnostic_reason ?? "需群发言人 ≥5 且个人发言 ≥30 条方可生成行为四字母卡。" }}
          </p>
        </div>
      </div>
    </section>

    <section v-if="trajectoryLanes.length" class="panel">
      <h3>成员参与轨迹泳道（首次观测 · 持续 / 间歇 / 沉寂重启 · 末次）</h3>
      <div class="swimlanes">
        <div v-for="lane in trajectoryLanes.slice(0, 15)" :key="lane.member_key" class="lane-row">
          <div class="lane-who">
            <MemberName :member="memberLookup(lane.member_key)" />
            <span class="lane-badge">{{ lane.status_zh }}</span>
          </div>
          <div class="lane-bars">
            <span
              v-for="(cnt, bi) in lane.weekly_counts"
              :key="bi"
              class="lane-cell"
              :style="{ opacity: cnt > 0 ? Math.min(1, 0.25 + cnt / 15) : 0.08 }"
              :title="`第 ${bi + 1} 周：${cnt} 条`"
            />
          </div>
          <small class="lane-span">{{ lane.first_date }} ～ {{ lane.last_date }}</small>
        </div>
      </div>
    </section>

    <section v-if="titleSnapshot" class="panel">
      <h3>
        群专属头衔观测快照档案（{{ titleSnapshot.holder_count }} 人 ·
        {{ titleSnapshot.unique_title_count }} 种头衔）
      </h3>
      <p class="disclaimer">{{ titleSnapshot.disclaimer }}</p>
      <div class="title-grid">
        <div v-for="h in titleSnapshot.holders" :key="h.member_key" class="title-card">
          <span class="title-badge">{{ h.latest_title }}</span>
          <MemberName :member="memberLookup(h.member_key)" />
          <small>{{ h.valid_message_count }} 条发言 · {{ h.active_days }} 活跃日</small>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.view-stack {
  display: grid;
  gap: 16px;
}
.split-layout {
  display: grid;
  grid-template-columns: 1.4fr 1fr;
  gap: 16px;
}
@media (max-width: 960px) {
  .split-layout {
    grid-template-columns: 1fr;
  }
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
h3 {
  margin: 0 0 12px;
  font-size: 15px;
}
.profile-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.profile-head h3 {
  margin: 0;
}
button {
  height: 30px;
  padding: 0 10px;
  border: 1px solid #0f766e;
  background: #f0fdfa;
  color: #0f766e;
  border-radius: 7px;
  cursor: pointer;
  font-size: 12px;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th,
.data-table td {
  text-align: left;
  padding: 8px;
  border-bottom: 1px solid #e2e8f0;
}
.data-table tbody tr {
  cursor: pointer;
}
.data-table tbody tr.selected {
  background: #f0fdfa;
}
.mini-kpis {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
}
.mini-kpi {
  background: #f8fafc;
  border-radius: 8px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.mini-kpi span {
  font-size: 12px;
  color: #64748b;
}
.mini-kpi strong {
  font-size: 16px;
}
.disclaimer {
  margin: 0 0 12px;
  font-size: 12px;
  color: #64748b;
  background: #f8fafc;
  padding: 8px 10px;
  border-radius: 8px;
}
.title-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 10px;
}
.title-card {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.title-badge {
  align-self: flex-start;
  background: #fef3c7;
  color: #92400e;
  font-size: 12px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
}
.empty {
  padding: 36px;
  text-align: center;
  color: #64748b;
}
.fp-box {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}
.fp-box h4 {
  margin: 0 0 8px;
  font-size: 13px;
}
.fp-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.fp-tag {
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  color: #115e59;
  border-radius: 999px;
  padding: 3px 9px;
  font-size: 12px;
}
.card-code {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}
.card-code strong {
  font-size: 22px;
  letter-spacing: 0.08em;
  color: #0f766e;
}
.axes-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 6px;
  margin-bottom: 8px;
}
.axis-chip {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 6px 8px;
  display: flex;
  flex-direction: column;
  font-size: 12px;
}
.swimlanes {
  display: grid;
  gap: 6px;
}
.lane-row {
  display: grid;
  grid-template-columns: 180px 1fr 165px;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}
.lane-who {
  display: flex;
  align-items: center;
  gap: 6px;
}
.lane-badge {
  background: #e2e8f0;
  color: #334155;
  border-radius: 999px;
  padding: 1px 6px;
  font-size: 10px;
}
.lane-bars {
  display: flex;
  gap: 2px;
  height: 14px;
}
.lane-cell {
  flex: 1;
  background: #0f766e;
  border-radius: 2px;
}
.lane-span {
  color: #64748b;
  text-align: right;
}
</style>
