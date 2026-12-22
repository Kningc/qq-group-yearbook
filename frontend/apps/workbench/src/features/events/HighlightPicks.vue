<script setup lang="ts">
import { api, type HighlightCandidatesResponse } from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useGroupFilters } from "../../shared/composables/useGroupFilters";
import { usePins } from "../../shared/composables/usePins";
import { formatNumber } from "../../shared/labels";
import { formatMinute } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

type Candidate = NonNullable<HighlightCandidatesResponse["candidates"]>[number];

const store = useWorkbenchStore();
const { data, busy, error, reload } = useDatasetQuery("highlights", useGroupFilters(), api.getHighlightCandidates);
const { add } = usePins();

function openAll(c: Candidate): void {
  void store.openWindowDrilldown(c.title, {
    start_ts_ms: c.start_ts_ms,
    end_ts_ms: c.end_ts_ms,
    everything: true,
  });
}
function pin(c: Candidate): void {
  void add({
    source_type: "highlight_candidate",
    title: c.title,
    summary: (c.trigger_reasons ?? []).join("；"),
    start_ts_ms: c.start_ts_ms,
    end_ts_ms: c.end_ts_ms,
    anchor_msg_id: c.anchor_msg_id,
    msg_ids: c.sample_msg_ids ?? [],
    metadata_json: { candidate_id: c.candidate_id, score: c.score },
  });
}
</script>

<template>
  <ErrorNotice :message="error" :retry="reload" />
  <template v-if="!data && busy">
    <p class="note">正在挑选片段，消息多时第一次要等几秒。</p>
    <el-skeleton animated :rows="10" />
  </template>
  <PageSection
    v-else-if="data"
    title="可能值得放进回顾的片段"
    note="按人数、密度、复读、引用和贴纸综合排序。收藏后可以在回顾工坊和 AI 叙事里使用。"
  >
    <AvailabilityState :status="data.availability" :reason="data.diagnostic_reason" />
    <ol class="plain-list plain-list--ruled">
      <li v-for="c in data.candidates ?? []" :key="c.candidate_id" class="candidate">
        <div class="stack candidate__text">
          <strong>{{ c.title }}</strong>
          <span class="note">
            <span class="figure">{{ formatMinute(c.start_ts_ms, store.filters.timezone) }}</span>，{{
              formatNumber(c.message_count)
            }} 条，{{ c.unique_users }} 人
          </span>
          <span class="cluster">
            <el-tag v-for="r in c.trigger_reasons ?? []" :key="r" type="info" effect="plain" disable-transitions>{{ r }}</el-tag>
          </span>
        </div>
        <span class="note">综合 {{ formatNumber(c.score, 1) }} 分</span>
        <span class="cluster">
          <el-button @click="openAll(c)">看原文</el-button>
          <el-button type="primary" plain :disabled="c.is_pinned" @click="pin(c)">
            {{ c.is_pinned ? "已收藏" : "收藏到回顾" }}
          </el-button>
        </span>
      </li>
    </ol>
  </PageSection>
</template>

<style scoped>
.candidate {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 24px;
}
.candidate__text {
  flex: 1 1 340px;
  gap: 4px;
}
</style>
