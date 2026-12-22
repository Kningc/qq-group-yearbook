<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type AiConfigResponse, type AiSlot, type AiSlotDto } from "../../shared/api/client";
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
const notice = ref<string | null>(null);

const slot = computed(() => config.value?.slots.find((s) => s.slot === active.value));
const slotUse = computed(() => SLOTS.find((s) => s.id === active.value)?.use);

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
  notice.value = null;
  try {
    await call();
    config.value = await api.getAiConfig();
    budget.value = config.value.max_budget_tokens;
    if (refill) fill();
    notice.value = done || null;
    emit("changed", config.value);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

function choose(id: AiSlot): void {
  active.value = id;
  notice.value = null;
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

const save = () => act(() => api.patchAiSlot(active.value, slotBody()), "已保存。", true);
const clearKey = () =>
  act(() => api.patchAiSlot(active.value, { clear_api_key: true }), "已删除密钥。", true);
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
  }, "已把地址、模型和刚填写的密钥用于全部五项。", true);

onMounted(() => act(async () => undefined, "", true));
</script>

<template>
  <div class="stack">
    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <p v-if="notice" class="banner-ok" role="status">{{ notice }}</p>
    <template v-if="config">
      <section class="panel stack">
        <label class="check">
          <input
            type="checkbox"
            :checked="config.enabled"
            :disabled="busy"
            data-testid="ai-switch"
            @change="act(() => api.patchAiConfig({ enabled: !config!.enabled }), '')"
          >
          <strong>开启 AI 功能</strong>
        </label>
        <p class="hint">
          关闭时不会产生任何外部请求，统计和报告不受影响。开启后，每次发送前仍要先看内容再确认。
        </p>
        <div class="row">
          <label class="field">
            单个任务的 token 上限
            <input v-model.number="budget" type="number" min="2000" step="1000">
          </label>
          <label class="field">
            默认确认方式
            <select
              :value="config.default_confirm_mode"
              @change="
                act(
                  () =>
                    api.patchAiConfig({
                      default_confirm_mode: ($event.target as HTMLSelectElement)
                        .value as AiConfigResponse['default_confirm_mode'],
                    }),
                  '',
                )
              "
            >
              <option value="strict">逐批确认</option>
              <option value="preauthorized">一次授权</option>
            </select>
          </label>
          <button
            type="button"
            :disabled="busy || budget === config.max_budget_tokens"
            @click="act(() => api.patchAiConfig({ max_budget_tokens: budget }), '已保存上限。')"
          >
            保存上限
          </button>
        </div>
      </section>

      <section class="panel stack">
        <h3>模型</h3>
        <div class="row" role="tablist" aria-label="模型用途">
          <button
            v-for="s in SLOTS"
            :key="s.id"
            type="button"
            role="tab"
            :aria-selected="active === s.id"
            :class="{ 'btn-primary': active === s.id }"
            @click="choose(s.id)"
          >
            {{ s.name }}{{ config.slots.find((c) => c.slot === s.id)?.configured ? "" : "（未配置）" }}
          </button>
        </div>
        <p class="hint">{{ slotUse }}。支持 OpenAI 兼容接口，也可以填本机模型的地址。</p>
        <form class="grid" autocomplete="off" @submit.prevent="save">
          <label class="field wide">
            服务地址
            <input v-model="draft.base_url" type="url" placeholder="https://…/v1" required>
          </label>
          <label class="field">模型名称<input v-model="draft.model" required></label>
          <label class="field">
            密钥
            <input
              v-model="draft.key"
              type="password"
              autocomplete="new-password"
              :placeholder="slot?.has_api_key ? `已保存 ${slot.key_mask}，留空不变` : '本机模型可不填'"
            >
          </label>
          <label class="field">单批输入上限<input v-model.number="draft.max_input_tokens" type="number" min="1500"></label>
          <label class="field">输出上限<input v-model.number="draft.max_output_tokens" type="number" min="100"></label>
          <label class="field">超时（秒）<input v-model.number="draft.timeout_s" type="number" min="1"></label>
          <label class="field">同时发送批数<input v-model.number="draft.concurrency" type="number" min="1" max="8"></label>
          <label class="field">每百万输入 token 单价<input v-model.number="draft.input_price" type="number" min="0" step="any"></label>
          <label class="field">每百万输出 token 单价<input v-model.number="draft.output_price" type="number" min="0" step="any"></label>
          <label class="field">
            温度（留空不发送）
            <input v-model.number="draft.temperature" type="number" min="0" max="2" step="0.1">
          </label>
          <label class="field">
            输出上限的参数名
            <select v-model="draft.token_param">
              <option value="max_tokens">max_tokens</option>
              <option value="max_completion_tokens">max_completion_tokens</option>
            </select>
          </label>
          <label class="check wide">
            <input v-model="draft.json_mode" type="checkbox">
            请求 JSON 输出格式（服务不支持时关闭）
          </label>
          <div class="row wide">
            <button type="submit" class="btn-primary" :disabled="busy">保存这一项</button>
            <button type="button" :disabled="busy || !draft.base_url || !draft.model" @click="saveAll">
              用于全部五项
            </button>
            <button v-if="slot?.has_api_key" type="button" class="btn-danger" :disabled="busy" @click="clearKey">
              删除密钥
            </button>
          </div>
        </form>
        <p class="hint">
          密钥以明文存在本机数据目录的 secrets 文件里，只有当前系统用户能读，不进入数据库、报告或日志。换成别的服务地址时，旧密钥会自动删除。
        </p>
      </section>
    </template>
  </div>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
<style scoped>
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  align-items: end;
}
.wide {
  grid-column: 1 / -1;
}
</style>
