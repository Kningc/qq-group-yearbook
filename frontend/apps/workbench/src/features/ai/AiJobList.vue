<script setup lang="ts">
import type { AiJobResponse } from "../../shared/api/client";
import {
  BATCH_STATUS_NAMES,
  batchError,
  coverageText,
  JOB_STATUS_NAMES,
  PHASE_NAMES,
} from "../../shared/ai/labels";
import { formatNumber } from "../../shared/labels";

defineProps<{ jobs: AiJobResponse[]; busy: boolean; timezone: string }>();
const emit = defineEmits<{
  (e: "open", job: AiJobResponse): void;
  (e: "retry", job: AiJobResponse, batchId: string): void;
  (e: "cancel", job: AiJobResponse): void;
  (e: "result", job: AiJobResponse): void;
}>();

const TONES: Record<string, string> = {
  SUCCEEDED: "ok",
  succeeded: "ok",
  FAILED: "bad",
  failed: "bad",
  skipped_budget: "bad",
  PAUSED: "warn",
  PENDING: "warn",
  awaiting: "warn",
};
</script>

<template>
  <p v-if="!jobs.length" class="panel hint">还没有 AI 任务。到“生成”里选择要写什么。</p>
  <ul v-else class="stack list">
    <li v-for="job in jobs" :key="job.job_id" class="panel stack" :data-status="job.status">
      <div class="row between">
        <h4>{{ job.label }}</h4>
        <span class="tag" :data-tone="TONES[job.status]">{{ JOB_STATUS_NAMES[job.status] }}</span>
      </div>
      <p class="hint">
        {{ new Date(job.created_at_ms).toLocaleString("zh-CN", { hour12: false, timeZone: timezone }) }}
        · 已用 {{ formatNumber(job.spent_tokens) }} / {{ formatNumber(job.max_budget_tokens) }} token
        <template v-if="coverageText(job.coverage)"> · {{ coverageText(job.coverage) }}</template>
      </p>
      <progress v-if="job.status === 'RUNNING'" :value="job.progress" max="1">{{ job.progress }}</progress>
      <details :open="job.status === 'FAILED'">
        <summary>{{ job.batches.length }} 个批次</summary>
        <ul class="batches">
          <li v-for="b in job.batches" :key="b.batch_id" class="row between">
            <span>{{ PHASE_NAMES[b.phase] ?? b.phase }} · {{ b.label }}</span>
            <span class="row">
              <span v-if="b.error_code" class="hint">{{ batchError(b.error_code) }}</span>
              <span v-if="b.status === 'awaiting' && b.phase !== job.awaiting_phase" class="tag">未发送</span>
              <span v-else class="tag" :data-tone="TONES[b.status]">{{ BATCH_STATUS_NAMES[b.status] }}</span>
              <button
                v-if="b.confirmed && (b.status === 'failed' || b.status === 'skipped_budget')"
                type="button"
                :disabled="busy || job.status === 'RUNNING'"
                @click="emit('retry', job, b.batch_id)"
              >
                重试这一批
              </button>
            </span>
          </li>
        </ul>
      </details>
      <div class="row">
        <button v-if="job.awaiting_phase || job.status === 'FAILED'" type="button" class="btn-primary" @click="emit('open', job)">
          {{ job.awaiting_phase ? "查看并确认" : "处理未完成的批次" }}
        </button>
        <button v-if="job.artifact_id" type="button" class="btn-primary" @click="emit('result', job)">
          查看文案
        </button>
        <button
          v-if="['PENDING', 'RUNNING', 'PAUSED'].includes(job.status)"
          type="button"
          :disabled="busy"
          @click="emit('cancel', job)"
        >
          取消任务
        </button>
      </div>
    </li>
  </ul>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
<style scoped>
.list,
.batches {
  margin: 0;
  padding: 0;
  list-style: none;
}
.batches {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  font-size: 13px;
}
summary {
  cursor: pointer;
  font-size: 13px;
}
progress {
  width: 100%;
}
</style>
