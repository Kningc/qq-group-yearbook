<script setup lang="ts">
import { ElMessage } from "element-plus";
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { TONES } from "../../shared/ai/labels";
import { api, type AiConfigResponse, type AiSlot, type AiSlotDto, type AiTone } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
import { useAiStore } from "../../stores/ai";
import { BUDGET, NUMBER_FIELDS, problemOf, rangeText, type NumberField } from "./slotFields";

const SLOTS: { id: AiSlot; name: string; use: string }[] = [
  { id: "ondemand", name: "文字模型", use: "读聊天、起标题、写小传和短评，都用它" },
  { id: "vlm", name: "识图模型", use: "给表情包和图片写说明，要能看图。不填也不影响其他功能" },
];

type Draft = Omit<AiSlotDto, "slot" | "configured" | "has_api_key" | "key_mask"> & { key: string };

const ai = useAiStore();
const config = ref<AiConfigResponse | null>(null);
const active = ref<AiSlot>("ondemand");
const draft = reactive({} as Draft);
const budget = ref(0);
const busy = ref(false);
const error = ref<string | null>(null);

const slot = computed(() => config.value?.slots.find((s) => s.slot === active.value));
const slotUse = computed(() => SLOTS.find((s) => s.id === active.value)?.use);

const form = ref<HTMLFormElement | null>(null);
const more = ref<string[]>([]);
const missing = ref(false);

/** An empty box is no number; for the temperature that means "do not send one". */
function setNumber(field: NumberField, value: unknown): void {
  (draft as Record<string, unknown>)[field.key] = value === "" ? null : Number(value);
}
const problems = computed(() =>
  Object.fromEntries(NUMBER_FIELDS.map((f) => [f.key, problemOf(f, draft[f.key])])),
);
/** Open the part that holds the first mistake and go there instead of sending it. */
async function ready(): Promise<boolean> {
  missing.value = !draft.base_url?.trim() || !draft.model?.trim();
  const wrong = NUMBER_FIELDS.some((f) => problems.value[f.key]);
  if (!missing.value && !wrong) return true;
  if (!missing.value) more.value = ["more"];
  await nextTick();
  form.value?.querySelector<HTMLInputElement>('[aria-invalid="true"]')?.focus();
  return false;
}

function fill(): void {
  const s = slot.value;
  if (!s) return;
  Object.assign(draft, {
    base_url: s.base_url,
    model: s.model,
    timeout_s: s.timeout_s,
    concurrency: s.concurrency,
    max_input_tokens: s.max_input_tokens,
    max_output_tokens: s.max_output_tokens,
    temperature: s.temperature,
    json_mode: s.json_mode,
    token_param: s.token_param,
    key: "",
  });
  missing.value = false;
}

/** `refill` replaces the slot form; other saves must not wipe what is being typed there. */
async function act(call: () => Promise<unknown>, done: string, refill = false): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    await call();
    config.value = await api.getAiConfig();
    budget.value = config.value.max_budget_tokens;
    if (refill) fill();
    if (done) ElMessage.success(done);
    await ai.loadConfig();
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

function choose(id: AiSlot): void {
  active.value = id;
  fill();
}

function slotBody(clear = false) {
  const { key, token_param, temperature, ...rest } = draft;
  return {
    ...rest,
    temperature: typeof temperature === "number" ? temperature : null,
    token_param: token_param as "max_tokens" | "max_completion_tokens",
    ...(key.trim() ? { api_key: key.trim() } : {}),
    ...(clear ? { clear_api_key: true } : {}),
  };
}

async function save(): Promise<void> {
  if (await ready()) await act(() => api.patchAiSlot(active.value, slotBody()), "已保存", true);
}
const clearKey = () =>
  act(() => api.patchAiSlot(active.value, { clear_api_key: true }), "已删除密钥", true);
onMounted(() => act(async () => undefined, "", true));
</script>

<template>
  <div class="page-stack">
    <ErrorNotice :message="error" />
    <template v-if="config">
      <PageSection title="开关和文风" note="关闭时不会向外发送任何请求，统计和报告不受影响，已经写好的内容也还在。">
        <el-switch
          :model-value="config.enabled"
          :disabled="busy"
          active-text="开启 AI 功能"
          aria-label="开启 AI 功能"
          data-testid="ai-switch"
          @change="act(() => api.patchAiConfig({ enabled: !config!.enabled }), '')"
        />
        <div class="stack">
          <el-radio-group
            :model-value="config.tone"
            :disabled="busy"
            aria-label="文风"
            @change="act(() => api.patchAiConfig({ tone: $event as AiTone }), '以后写的内容会换成这种语气')"
          >
            <el-radio-button v-for="t in TONES" :key="t.id" :value="t.id">{{ t.name }}</el-radio-button>
          </el-radio-group>
          <p class="note">{{ TONES.find((t) => t.id === config!.tone)?.use }}。不拿外貌、收入、健康和感情开玩笑。</p>
        </div>
        <div class="cluster cluster--end">
          <label class="labelled">
            单次最多用多少 token
            <el-input-number v-model="budget" :min="BUDGET.min" :max="BUDGET.max" :step="10000" aria-label="单次的 token 上限" />
          </label>
          <el-button
            :disabled="busy || budget === config.max_budget_tokens"
            @click="act(() => api.patchAiConfig({ max_budget_tokens: budget }), '已保存上限')"
          >
            保存上限
          </el-button>
        </div>
      </PageSection>

      <PageSection title="模型" note="支持兼容 OpenAI 的接口，也可以填本机模型的地址。">
        <el-radio-group :model-value="active" aria-label="模型用途" @change="choose($event as AiSlot)">
          <el-radio-button v-for="s in SLOTS" :key="s.id" :value="s.id">
            {{ s.name }}{{ config.slots.find((c) => c.slot === s.id)?.configured ? "" : "（未配置）" }}
          </el-radio-button>
        </el-radio-group>
        <p class="note">{{ slotUse }}。</p>
        <form ref="form" class="stack" autocomplete="off" novalidate @submit.prevent="save">
          <div class="fields">
            <label class="labelled wide">
              服务地址
              <el-input
                v-model="draft.base_url"
                type="url"
                placeholder="https://…/v1"
                :aria-invalid="missing && !draft.base_url?.trim()"
              />
              <small v-if="missing && !draft.base_url?.trim()" class="wrong">要填服务地址</small>
            </label>
            <label class="labelled">
              模型名称
              <el-input v-model="draft.model" :aria-invalid="missing && !draft.model?.trim()" />
              <small v-if="missing && !draft.model?.trim()" class="wrong">要填模型名称</small>
            </label>
            <label class="labelled">
              密钥
              <el-input
                v-model="draft.key"
                type="password"
                autocomplete="new-password"
                :placeholder="slot?.has_api_key ? `已保存 ${slot.key_mask}，留空不变` : '本机模型可不填'"
              />
            </label>
          </div>
          <el-collapse v-model="more">
            <el-collapse-item name="more" title="更多参数">
              <div class="fields">
                <label v-for="f in NUMBER_FIELDS" :key="f.key" class="labelled">
                  {{ f.name }}
                  <el-input
                    :model-value="draft[f.key] ?? ''"
                    type="number"
                    :min="f.min"
                    :max="f.max"
                    :step="f.step"
                    :aria-label="f.name"
                    :aria-invalid="Boolean(problems[f.key])"
                    :class="{ invalid: problems[f.key] }"
                    @update:model-value="setNumber(f, $event)"
                  />
                  <small :class="{ wrong: problems[f.key] }">
                    {{ problems[f.key] ? `${problems[f.key]}，范围 ${rangeText(f)}` : rangeText(f) }}
                  </small>
                </label>
                <label class="labelled">
                  输出上限的参数名
                  <el-select v-model="draft.token_param" aria-label="输出上限的参数名">
                    <el-option value="max_tokens" label="max_tokens" />
                    <el-option value="max_completion_tokens" label="max_completion_tokens" />
                  </el-select>
                </label>
                <el-checkbox v-model="draft.json_mode" class="wide">请求 JSON 输出格式（服务不支持时关闭）</el-checkbox>
              </div>
            </el-collapse-item>
          </el-collapse>
          <div class="cluster">
            <el-button native-type="submit" type="primary" :loading="busy">保存</el-button>
            <el-button v-if="slot?.has_api_key" type="danger" plain :disabled="busy" @click="clearKey">删除密钥</el-button>
          </div>
        </form>
        <p class="note">
          密钥以明文存在本机数据目录的 secrets 文件里，只有当前系统用户能读，不进入数据库、报告或日志。换成别的服务地址时，旧密钥会自动删除。
        </p>
      </PageSection>
    </template>
  </div>
</template>

<style scoped>
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
  align-items: start;
}
.labelled small {
  color: var(--ink-3);
  font-size: 12px;
}
.labelled small.wrong {
  color: var(--el-color-danger);
}
.invalid :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--el-color-danger) inset;
}
.wide {
  grid-column: 1 / -1;
}
</style>
