<script setup lang="ts">
import { ElMessage } from "element-plus";
import { computed, onMounted, reactive, ref } from "vue";
import { api, type AiConfigResponse, type AiSlot, type AiSlotDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";

const emit = defineEmits<{ (e: "changed", config: AiConfigResponse): void }>();

const SLOTS: { id: AiSlot; name: string; use: string }[] = [
  { id: "microcopy", name: "卡片短评", use: "只发送统计摘要，小模型即可" },
  { id: "map", name: "分期阅读", use: "逐段读聊天，适合便宜的模型" },
  { id: "reduce", name: "汇总成稿", use: "合并并写成群史，适合较强的模型" },
  { id: "ondemand", name: "按需解读与重写", use: "解读单个事件、搭档或对比" },
  { id: "vlm", name: "图片说明", use: "需要能看图的模型" },
];

type Draft = Omit<AiSlotDto, "slot" | "configured" | "has_api_key" | "key_mask"> & { key: string };

const config = ref<AiConfigResponse | null>(null);
const active = ref<AiSlot>("microcopy");
const draft = reactive({} as Draft);
const budget = ref(0);
const busy = ref(false);
const error = ref<string | null>(null);

const slot = computed(() => config.value?.slots.find((s) => s.slot === active.value));
const slotUse = computed(() => SLOTS.find((s) => s.id === active.value)?.use);

/** An empty box means "do not send a temperature", which the API stores as null. */
const temperature = computed({
  get: () => draft.temperature ?? "",
  set: (value: number | string) => (draft.temperature = typeof value === "number" ? value : null),
});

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
    input_price: s.input_price,
    output_price: s.output_price,
    key: "",
  });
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
    emit("changed", config.value);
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

const save = () => act(() => api.patchAiSlot(active.value, slotBody()), "已保存", true);
const clearKey = () =>
  act(() => api.patchAiSlot(active.value, { clear_api_key: true }), "已删除密钥", true);
/** Copies address, model, and a key typed just now; a stored key can never be read back. */
const saveAll = () =>
  act(async () => {
    for (const s of SLOTS) {
      const own = s.id === active.value;
      const body = slotBody();
      await api.patchAiSlot(
        s.id,
        own ? body : { base_url: body.base_url, model: body.model, api_key: body.api_key },
      );
    }
  }, "已把地址、模型和刚填写的密钥用于全部五项", true);

onMounted(() => act(async () => undefined, "", true));
</script>

<template>
  <div class="page-stack">
    <ErrorNotice :message="error" />
    <template v-if="config">
      <PageSection
        title="开关和预算"
        note="关闭时不会向外发送任何请求，统计和报告不受影响。开启后，每次发送前仍要先看内容再确认。"
      >
        <el-switch
          :model-value="config.enabled"
          :disabled="busy"
          active-text="开启 AI 功能"
          aria-label="开启 AI 功能"
          data-testid="ai-switch"
          @change="act(() => api.patchAiConfig({ enabled: !config!.enabled }), '')"
        />
        <div class="cluster cluster--end">
          <label class="labelled">
            单个任务最多用多少 token
            <el-input-number v-model="budget" :min="2000" :step="1000" aria-label="单个任务的 token 上限" />
          </label>
          <el-button
            :disabled="busy || budget === config.max_budget_tokens"
            @click="act(() => api.patchAiConfig({ max_budget_tokens: budget }), '已保存上限')"
          >
            保存上限
          </el-button>
          <label class="labelled">
            默认确认方式
            <el-select
              :model-value="config.default_confirm_mode"
              aria-label="默认确认方式"
              class="mode"
              @change="act(() => api.patchAiConfig({ default_confirm_mode: $event }), '')"
            >
              <el-option value="strict" label="逐批确认" />
              <el-option value="preauthorized" label="一次授权" />
            </el-select>
          </label>
        </div>
      </PageSection>

      <PageSection title="模型" note="支持兼容 OpenAI 的接口，也可以填本机模型的地址。五种用途可以用不同的模型。">
        <el-radio-group :model-value="active" aria-label="模型用途" @change="choose($event as AiSlot)">
          <el-radio-button v-for="s in SLOTS" :key="s.id" :value="s.id">
            {{ s.name }}{{ config.slots.find((c) => c.slot === s.id)?.configured ? "" : "（未配置）" }}
          </el-radio-button>
        </el-radio-group>
        <p class="note">{{ slotUse }}。</p>
        <form class="stack" autocomplete="off" @submit.prevent="save">
          <div class="fields">
            <label class="labelled wide">服务地址<el-input v-model="draft.base_url" type="url" placeholder="https://…/v1" required /></label>
            <label class="labelled">模型名称<el-input v-model="draft.model" required /></label>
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
          <el-collapse>
            <el-collapse-item title="更多参数">
              <div class="fields">
                <label class="labelled">单批输入上限<el-input v-model.number="draft.max_input_tokens" type="number" min="1500" /></label>
                <label class="labelled">输出上限<el-input v-model.number="draft.max_output_tokens" type="number" min="100" /></label>
                <label class="labelled">超时（秒）<el-input v-model.number="draft.timeout_s" type="number" min="1" /></label>
                <label class="labelled">同时发送批数<el-input v-model.number="draft.concurrency" type="number" min="1" max="8" /></label>
                <label class="labelled">每百万输入 token 单价<el-input v-model.number="draft.input_price" type="number" min="0" step="any" /></label>
                <label class="labelled">每百万输出 token 单价<el-input v-model.number="draft.output_price" type="number" min="0" step="any" /></label>
                <label class="labelled">温度（留空不发送）<el-input v-model.number="temperature" type="number" min="0" max="2" step="0.1" /></label>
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
            <el-button native-type="submit" type="primary" :loading="busy">保存这一项</el-button>
            <el-button :disabled="busy || !draft.base_url || !draft.model" @click="saveAll">用于全部五项</el-button>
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
  align-items: end;
}
.wide {
  grid-column: 1 / -1;
}
.mode {
  width: 140px;
}
</style>
