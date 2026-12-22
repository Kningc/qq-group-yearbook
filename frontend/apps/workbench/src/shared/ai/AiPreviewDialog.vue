<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { api, type AiBatchDetailResponse, type AiJobResponse } from "../api/client";
import ModalDialog from "../components/ModalDialog.vue";
import { errorText, formatNumber } from "../labels";
import { batchError, coverageText, PHASE_NAMES } from "./labels";
import { useAiJob } from "./useAiJob";

const props = defineProps<{ initial: AiJobResponse; groupId: string }>();
const emit = defineEmits<{
  (e: "close"): void;
  (e: "changed", job: AiJobResponse): void;
  (e: "finished", job: AiJobResponse): void;
}>();

const { job, busy, error, track, confirm, retry, proceed } = useAiJob((next) => {
  emit("changed", next);
  if (next.status === "SUCCEEDED") emit("finished", next);
});
track(props.initial);

const details = reactive<Record<string, AiBatchDetailResponse>>({});
const textOk = reactive<Record<string, boolean>>({});
const imagesOk = reactive<Record<string, boolean>>({});
const openId = ref<string | null>(null);
const detailError = ref<string | null>(null);
const grantOk = ref(false);

/** Map batches left over from a partial run stay unsent; only the current phase can be confirmed. */
const awaiting = computed(
  () =>
    job.value?.batches.filter(
      (b) => b.status === "awaiting" && b.phase === job.value?.awaiting_phase,
    ) ?? [],
);
const failed = computed(
  () =>
    job.value?.batches.filter((b) => b.status === "failed" || b.status === "skipped_budget") ?? [],
);
const succeeded = computed(
  () => job.value?.batches.filter((b) => b.status === "succeeded") ?? [],
);
const phase = computed(() => job.value?.awaiting_phase ?? null);
const isGrant = computed(() => job.value?.confirm_mode === "preauthorized");
/** Every phase one click would allow. Without the complete list there is nothing to consent to. */
const grantReady = computed(() => {
  const phases = (job.value?.grant ?? []).filter((g) => g.base_url && g.model).map((g) => g.phase);
  return Boolean(job.value?.preauth_hash) && phases.join() === "map,reduce";
});
const chosen = computed(() =>
  awaiting.value.filter((b) => textOk[b.batch_id] && (!b.image_hash || imagesOk[b.batch_id])),
);
const ready = computed(() => (isGrant.value ? grantOk.value && grantReady.value : chosen.value.length > 0));
const running = computed(() => job.value?.status === "RUNNING");
const tokens = computed(() =>
  awaiting.value.reduce((sum, b) => sum + b.est_input_tokens + b.max_output_tokens, 0),
);
const cost = computed(() => awaiting.value.reduce((sum, b) => sum + b.est_cost, 0));

async function open(batchId: string): Promise<void> {
  if (openId.value === batchId) {
    openId.value = null;
    return;
  }
  openId.value = batchId;
  detailError.value = null;
  if (details[batchId] || !job.value) return;
  try {
    details[batchId] = await api.getAiBatch(job.value.job_id, batchId);
  } catch (err) {
    detailError.value = errorText(err);
  }
}

/** The readable parts of the request, exactly as they will be sent. */
function messages(detail: AiBatchDetailResponse): { role: string; text: string }[] {
  const raw = detail.request_body.messages as { role: string; content: unknown }[];
  return raw.map((m) => ({
    role: m.role === "system" ? "写作要求" : "发送的内容",
    text:
      typeof m.content === "string"
        ? m.content
        : (m.content as { type: string; text?: string }[])
            .map((p) => (p.type === "text" ? p.text : "〔图片〕"))
            .join("\n"),
  }));
}

async function send(): Promise<void> {
  await confirm(
    props.groupId,
    isGrant.value
      ? []
      : chosen.value.map((batch) => ({ batch, images: Boolean(batch.image_hash) })),
  );
}

// A new phase means new content: open it, and never carry a tick over.
watch(
  phase,
  (next) => {
    const first = awaiting.value[0];
    if (next && first && openId.value !== first.batch_id) void open(first.batch_id);
  },
  { immediate: true },
);
</script>

<template>
  <ModalDialog
    v-if="job"
    wide
    :title="phase ? `确认要发送的内容 · ${PHASE_NAMES[phase] ?? phase}` : job.label"
    @close="emit('close')"
  >
    <p v-if="running" role="status" class="hint">
      正在等待模型返回（{{ succeeded.length }} / {{ job.batches.length }} 批）。可以关闭窗口，任务会继续。
    </p>

    <template v-else-if="phase">
      <p class="hint">
        下面是脱敏后的完整请求，还没有发送。成员已换成代号，账号、联系方式和链接参数已遮蔽。
        <template v-if="phase === 'reduce'">这是第二阶段，内容来自刚才各批的结果，需要重新确认。</template>
      </p>
      <ol v-if="isGrant && grantReady" class="steps" data-testid="grant-steps">
        <li v-for="(g, i) in job.grant" :key="g.phase">
          <strong>第 {{ i + 1 }} 步 · {{ PHASE_NAMES[g.phase] ?? g.phase }}</strong>
          <span>发送到 {{ g.base_url }}</span>
          <span>模型 {{ g.model }}</span>
          <span class="hint">
            {{
              g.phase === "map"
                ? `${awaiting.length} 批，内容见下方`
                : "内容由第 1 步的结果和本地统计组成，发送前不再展示"
            }}
          </span>
        </li>
      </ol>
      <p v-else-if="isGrant" class="banner-err" role="alert">
        无法读取完整的授权范围，不能一次授权。请关闭后重新预览。
      </p>
      <dl class="facts">
        <template v-if="!isGrant">
          <div><dt>发送到</dt><dd>{{ awaiting[0].base_url }}</dd></div>
          <div><dt>模型</dt><dd>{{ awaiting[0].model }}</dd></div>
        </template>
        <div>
          <dt>{{ isGrant ? "第 1 步预计用量" : "预计用量" }}</dt>
          <dd>
            最多 {{ formatNumber(tokens) }} token<template v-if="cost">，约 {{ cost.toFixed(4) }}</template>
          </dd>
        </div>
        <div>
          <dt>{{ isGrant ? "两步合计上限" : "任务预算" }}</dt>
          <dd>{{ formatNumber(job.max_budget_tokens) }} token，已用 {{ formatNumber(job.spent_tokens) }}</dd>
        </div>
        <div v-if="coverageText(job.coverage)">
          <dt>范围</dt><dd>{{ coverageText(job.coverage) }}</dd>
        </div>
      </dl>

      <ul class="batches">
        <li v-for="b in awaiting" :key="b.batch_id">
          <div class="row between">
            <strong>{{ b.label }}</strong>
            <span class="hint">
              {{ coverageText(b.coverage) || `约 ${formatNumber(b.est_input_tokens)} token` }}
            </span>
            <button
              type="button"
              :aria-expanded="openId === b.batch_id"
              @click="open(b.batch_id)"
            >
              {{ openId === b.batch_id ? "收起内容" : "查看内容" }}
            </button>
          </div>
          <div v-if="openId === b.batch_id" class="request">
            <p v-if="detailError" class="banner-err" role="alert">{{ detailError }}</p>
            <p v-else-if="!details[b.batch_id]" class="hint">正在读取…</p>
            <template v-else>
              <section v-for="m in messages(details[b.batch_id])" :key="m.role">
                <h4>{{ m.role }}</h4>
                <pre tabindex="0">{{ m.text }}</pre>
              </section>
              <section v-if="b.image_hash">
                <h4>发送的图片（已压缩并去除元数据）</h4>
                <div class="thumbs">
                  <img
                    v-for="(img, i) in details[b.batch_id].images ?? []"
                    :key="img.md5"
                    :src="img.data_uri"
                    :alt="`待发送图片 ${i + 1}`"
                  >
                </div>
              </section>
            </template>
          </div>
          <div v-if="!isGrant" class="row">
            <label class="check">
              <input v-model="textOk[b.batch_id]" type="checkbox" :disabled="!details[b.batch_id]">
              {{ b.image_hash ? "确认发送这段文字" : "看过了，确认发送这一批" }}
            </label>
            <label v-if="b.image_hash" class="check">
              <input v-model="imagesOk[b.batch_id]" type="checkbox" :disabled="!details[b.batch_id]">
              确认发送这些图片
            </label>
            <span v-if="!details[b.batch_id]" class="hint">先查看内容，才能确认</span>
          </div>
        </li>
      </ul>
      <label v-if="isGrant" class="check grant">
        <input v-model="grantOk" type="checkbox" :disabled="!grantReady">
        一次授权：按上面两步，向列出的地址和模型发送，合计不超过上限，中间不再询问
      </label>
    </template>

    <template v-else-if="job.status === 'FAILED'">
      <p class="banner-err" role="alert">
        {{ failed.length ? `${failed.length} 批没有完成，已完成的 ${succeeded.length} 批会保留。` : `任务没有完成：${batchError(job.error_detail) || "请重试"}。` }}
      </p>
      <ul class="batches">
        <li v-for="b in failed" :key="b.batch_id" class="row between">
          <strong>{{ b.label }}</strong><span>{{ batchError(b.error_code) }}</span>
        </li>
      </ul>
    </template>
    <p v-else-if="job.status === 'SUCCEEDED'" class="banner-ok">已完成。</p>
    <p v-else class="hint">任务已取消。</p>

    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <template #actions>
      <button type="button" @click="emit('close')">{{ phase ? "不发送" : "关闭" }}</button>
      <button v-if="phase && !running" type="button" class="btn-primary" :disabled="!ready || busy" @click="send">
        {{ isGrant ? "授权并发送" : `发送所选 ${chosen.length} 批` }}
      </button>
      <template v-if="job.status === 'FAILED'">
        <button v-if="succeeded.length" type="button" :disabled="busy" @click="proceed">
          用已完成的部分继续
        </button>
        <button type="button" class="btn-primary" :disabled="busy" @click="retry()">
          重试未完成的批次
        </button>
      </template>
    </template>
  </ModalDialog>
</template>

<style scoped src="./ai.css"></style>
<style scoped>
.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 8px 16px;
  margin: 0;
}
.facts dt {
  font-size: 12px;
  color: #64748b;
}
.facts dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.steps {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.steps li {
  display: grid;
  gap: 2px;
  padding: 12px;
  background: #f8fafc;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.batches {
  display: grid;
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.batches > li {
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
.request {
  display: grid;
  gap: 10px;
  margin: 10px 0;
}
pre {
  max-height: 300px;
  margin: 4px 0 0;
  padding: 10px 12px;
  overflow: auto;
  background: #f8fafc;
  border-radius: 6px;
  font: 12px/1.7 ui-monospace, SFMono-Regular, Menlo, monospace;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.thumbs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 6px;
}
.thumbs img {
  width: 104px;
  height: 104px;
  object-fit: contain;
  background: #f8fafc;
  border-radius: 6px;
}
.grant {
  padding: 12px;
  background: #fffbeb;
  border-radius: 8px;
}
</style>
