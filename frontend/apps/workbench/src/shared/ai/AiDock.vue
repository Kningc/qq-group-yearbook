<script setup lang="ts">
/** Follows running AI work on every page, and asks when something needs an answer. */
import { computed, ref } from "vue";
import { useAiStore } from "../../stores/ai";
import type { AiJobResponse } from "../api/client";
import ModalDialog from "../components/ModalDialog.vue";
import { formatNumber } from "../labels";
import AiGrantDialog from "./AiGrantDialog.vue";
import AiRequestDialog from "./AiRequestDialog.vue";
import { failureReasons, RISK_NAMES } from "./labels";

const ai = useAiStore();
const looking = ref<{ job: string; batch: string } | null>(null);
const later = ref<string[]>([]);

const count = (j: AiJobResponse, ...states: string[]) =>
  j.batches.filter((b) => states.includes(b.status)).length;
const risky = computed(() => ai.jobs.find((j) => j.status === "PAUSED" && !later.value.includes(j.job_id)) ?? null);
const listed = computed(() => ai.jobs.filter((j) => j !== risky.value));

function line(j: AiJobResponse): string {
  const done = `${count(j, "succeeded")} / ${j.batches.length}`;
  if (j.status === "RUNNING") {
    const spent = j.spent_tokens ? `，已用 ${formatNumber(j.spent_tokens)} token` : "";
    return j.batches.length > 1 ? `写好 ${done}${spent}` : `正在写${spent}`;
  }
  if (j.status === "PAUSED") return `有 ${count(j, "awaiting")} 份要你看过再发`;
  return `写好 ${done}，${failureReasons(j.batches).join("；") || "其余没有完成"}`;
}
</script>

<template>
  <AiGrantDialog v-if="ai.pending" />
  <ModalDialog v-if="risky" wide title="有些内容没遮干净，要发吗" @close="later.push(risky.job_id)">
    <p class="note">
      “{{ risky.label }}”里有 {{ count(risky, "awaiting") }} 份内容，遮掉隐私后还剩下这些，程序没有把握。它们还没有发出去，其他内容不受影响。
    </p>
    <ul class="plain-list plain-list--ruled">
      <li v-for="b in risky.batches.filter((x) => x.status === 'awaiting')" :key="b.batch_id" class="stack">
        <div class="cluster cluster--between">
          <strong>{{ b.label }}</strong>
          <el-button link type="primary" @click="looking = { job: risky.job_id, batch: b.batch_id }">看全部内容</el-button>
        </div>
        <span v-for="(r, i) in b.risks" :key="i">{{ RISK_NAMES[r.kind] }}：<q>{{ r.excerpt }}</q></span>
      </li>
    </ul>
    <template #actions>
      <el-button @click="ai.cancel(risky)">不发送</el-button>
      <el-button type="primary" @click="ai.resume(risky, true)">不是隐私，或者我不介意，发送</el-button>
    </template>
  </ModalDialog>
  <AiRequestDialog
    v-if="looking"
    :key="looking.batch"
    :job-id="looking.job"
    :batch-id="looking.batch"
    @close="looking = null"
  />

  <aside v-if="listed.length" class="dock" aria-label="AI 正在做的事" aria-live="polite">
    <div v-for="j in listed" :key="j.job_id" class="job">
      <strong>{{ j.label }}</strong>
      <span class="note">{{ line(j) }}</span>
      <el-progress
        v-if="j.status === 'RUNNING'"
        :percentage="Math.round((100 * count(j, 'succeeded', 'failed', 'skipped_budget')) / j.batches.length)"
        :indeterminate="j.batches.length === 1"
        :show-text="false"
      />
      <div class="cluster">
        <el-button v-if="j.status === 'RUNNING'" size="small" @click="ai.cancel(j)">停下</el-button>
        <template v-else-if="j.status === 'PAUSED'">
          <el-button size="small" type="primary" @click="later = later.filter((x) => x !== j.job_id)">看一看</el-button>
        </template>
        <template v-else>
          <el-button size="small" type="primary" @click="ai.resume(j)">重试没写成的</el-button>
          <el-button size="small" @click="ai.dismiss(j.job_id)">关闭</el-button>
        </template>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.dock {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 30;
  display: grid;
  gap: 1px;
  width: min(340px, calc(100vw - 32px));
  max-height: 60vh;
  overflow-y: auto;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--line);
  box-shadow: var(--shadow-panel);
}
.job {
  display: grid;
  gap: 8px;
  padding: 14px 16px;
  background: var(--page);
  overflow-wrap: anywhere;
}
q {
  overflow-wrap: anywhere;
}
</style>
