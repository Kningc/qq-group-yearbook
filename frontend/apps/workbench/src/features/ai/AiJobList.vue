<script setup lang="ts">
import type { AiJobResponse } from "../../shared/api/client";
import {
  BATCH_STATUS_NAMES,
  batchError,
  coverageText,
  JOB_STATUS_NAMES,
  PHASE_NAMES,
} from "../../shared/ai/labels";
import PageSection from "../../shared/components/PageSection.vue";
import { formatNumber } from "../../shared/labels";
import { formatMinute } from "../../shared/time";

defineProps<{ jobs: AiJobResponse[]; busy: boolean; timezone: string }>();
const emit = defineEmits<{
  (e: "open", job: AiJobResponse): void;
  (e: "retry", job: AiJobResponse, batchId: string): void;
  (e: "cancel", job: AiJobResponse): void;
  (e: "result", job: AiJobResponse): void;
}>();

const TONES: Record<string, "success" | "danger" | "warning"> = {
  SUCCEEDED: "success",
  succeeded: "success",
  FAILED: "danger",
  failed: "danger",
  skipped_budget: "danger",
  PAUSED: "warning",
  PENDING: "warning",
  awaiting: "warning",
};
</script>

<template>
  <el-empty v-if="!jobs.length" description="还没有任务。先在“生成”里选要写什么" />
  <ul v-else class="plain-list jobs">
    <li v-for="job in jobs" :key="job.job_id" :data-status="job.status">
      <PageSection :title="job.label">
        <template #note>
          {{ formatMinute(job.created_at_ms, timezone) }}，已用 {{ formatNumber(job.spent_tokens) }} /
          {{ formatNumber(job.max_budget_tokens) }} token<template v-if="coverageText(job.coverage)">，{{ coverageText(job.coverage) }}</template>
        </template>
        <template #actions>
          <el-tag :type="TONES[job.status] ?? 'info'" disable-transitions>{{ JOB_STATUS_NAMES[job.status] }}</el-tag>
        </template>
        <el-progress v-if="job.status === 'RUNNING'" :percentage="Math.round(job.progress * 100)" />
        <el-collapse :model-value="job.status === 'FAILED' ? 'batches' : ''">
          <el-collapse-item name="batches" :title="`${job.batches.length} 个批次`">
            <ul class="plain-list plain-list--ruled">
              <li v-for="b in job.batches" :key="b.batch_id" class="cluster cluster--between batch">
                <span>{{ PHASE_NAMES[b.phase] ?? b.phase }}：{{ b.label }}</span>
                <span class="cluster">
                  <span v-if="b.error_code" class="note">{{ batchError(b.error_code) }}</span>
                  <el-tag v-if="b.status === 'awaiting' && b.phase !== job.awaiting_phase" type="info" disable-transitions>未发送</el-tag>
                  <el-tag v-else :type="TONES[b.status] ?? 'info'" disable-transitions>{{ BATCH_STATUS_NAMES[b.status] }}</el-tag>
                  <el-button
                    v-if="b.confirmed && (b.status === 'failed' || b.status === 'skipped_budget')"
                    size="small"
                    :disabled="busy || job.status === 'RUNNING'"
                    @click="emit('retry', job, b.batch_id)"
                  >
                    重试这一批
                  </el-button>
                </span>
              </li>
            </ul>
          </el-collapse-item>
        </el-collapse>
        <div class="cluster">
          <el-button v-if="job.awaiting_phase || job.status === 'FAILED'" type="primary" @click="emit('open', job)">
            {{ job.awaiting_phase ? "查看并确认" : "处理未完成的批次" }}
          </el-button>
          <el-button v-if="job.artifact_id" type="primary" @click="emit('result', job)">查看文案</el-button>
          <el-button v-if="['PENDING', 'RUNNING', 'PAUSED'].includes(job.status)" :disabled="busy" @click="emit('cancel', job)">
            取消任务
          </el-button>
        </div>
      </PageSection>
    </li>
  </ul>
</template>

<style scoped>
.jobs {
  gap: 36px;
}
.plain-list--ruled > .batch {
  padding: 8px 0;
}
</style>
