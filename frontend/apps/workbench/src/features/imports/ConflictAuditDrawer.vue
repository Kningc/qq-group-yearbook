<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api, type ConflictAuditResponse, type DatasetDto } from "../../shared/api/client";
import { errorText, FIELD_LABELS } from "../../shared/labels";
import { formatTs } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

type Category = ConflictAuditResponse["category"];

const props = defineProps<{ dataset: DatasetDto }>();
const emit = defineEmits<{ (e: "close"): void }>();

const PAGE = 50;
const TABS: { id: Category; label: string; hint: string }[] = [
  { id: "message_fact", label: "消息事实冲突", hint: "同一条消息在各份导入中的内容互相矛盾，例如后来被撤回。" },
  { id: "field_completion", label: "字段补全", hint: "一份导入缺少的字段在另一份中存在，内容并不矛盾。" },
  { id: "identity_observation", label: "身份观测", hint: "同一成员在各份导入中的名片、昵称或头衔不同。" },
  { id: "media_path", label: "媒体路径", hint: "同一个媒体文件在各份导入中的保存位置或下载地址不同。" },
];
const MESSAGE_FIELDS: Record<string, string> = {
  is_recalled: "撤回状态",
  is_system: "系统消息标记",
  ts_ms: "发送时间",
  member_key: "发送者",
  elements: "消息内容",
  clean_text: "文本",
  at_member_keys: "提及的成员",
  reply_to_msg_id: "引用的消息",
  raw_type: "消息类型",
  seq_raw: "消息序号",
};

const store = useWorkbenchStore();
const category = ref<Category>("message_fact");
const data = ref<ConflictAuditResponse | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);
let seq = 0;

const shown = computed(() => {
  const d = data.value;
  return d ? d.messages.length + d.identities.length + d.media_paths.length : 0;
});
const activeHint = computed(() => TABS.find((t) => t.id === category.value)?.hint);

function importLabel(id: string): string {
  return data.value?.imports.find((i) => i.import_id === id)?.source_label ?? id;
}
function fieldNames(fields: string[]): string {
  return fields.map((f) => MESSAGE_FIELDS[f] ?? f).join("、");
}

async function load(offset = 0): Promise<void> {
  const current = ++seq;
  loading.value = true;
  error.value = null;
  try {
    const res = await api.getConflictAudit(props.dataset.dataset_id, {
      category: category.value,
      limit: PAGE,
      offset,
    });
    if (current !== seq) return;
    const prev = data.value;
    data.value =
      offset && prev
        ? {
            ...res,
            messages: [...prev.messages, ...res.messages],
            identities: [...prev.identities, ...res.identities],
            media_paths: [...prev.media_paths, ...res.media_paths],
          }
        : res;
  } catch (err) {
    if (current === seq) error.value = errorText(err);
  } finally {
    if (current === seq) loading.value = false;
  }
}

function select(next: Category): void {
  category.value = next;
  if (data.value) data.value = { ...data.value, messages: [], identities: [], media_paths: [] };
  void load();
}

onMounted(() => load());
</script>

<template>
  <aside class="audit-backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
    <div class="audit" role="dialog" aria-modal="true" aria-label="导入差异审计">
      <header>
        <div>
          <h3>导入差异审计</h3>
          <p class="hint">{{ dataset.name }} · {{ dataset.import_ids.length }} 份导入</p>
        </div>
        <button type="button" @click="emit('close')">关闭</button>
      </header>
      <div class="tabs" role="tablist">
        <button
          v-for="t in TABS"
          :key="t.id"
          type="button"
          role="tab"
          :aria-selected="category === t.id"
          :class="{ 'btn-primary': category === t.id }"
          @click="select(t.id)"
        >
          {{ t.label }} {{ data ? (data.totals[t.id] ?? 0).toLocaleString() : "" }}
        </button>
      </div>
      <div class="body">
        <p class="hint">{{ activeHint }}</p>
        <p v-if="error" class="banner-err" role="alert">
          {{ error }} <button type="button" @click="load()">重试</button>
        </p>
        <p v-else-if="!loading && data && shown === 0" class="hint">没有这类差异。</p>

        <article v-for="m in data?.messages ?? []" :key="m.msg_id" class="card">
          <p class="meta">
            {{ formatTs(m.ts_ms, store.filters.timezone) }}
            <span v-if="m.contradicting_fields.length">
              · 不一致：{{ fieldNames(m.contradicting_fields) }}
            </span>
            <span v-if="m.completing_fields.length">
              · 补全：{{ fieldNames(m.completing_fields) }}
            </span>
          </p>
          <div
            v-for="v in m.variants"
            :key="v.variant_hash"
            class="variant"
            :class="{ 'variant--active': v.is_effective }"
          >
            <p class="meta">
              <strong v-if="v.is_effective">当前采用</strong>
              <span>{{ v.import_ids.map(importLabel).join("、") }}</span>
            </p>
            <p class="text">
              {{ v.sender_display_name }}：{{
                v.is_recalled ? "[已撤回]" : v.rendered_text || "[非文本消息]"
              }}
            </p>
          </div>
          <p class="meta">裁决依据：{{ m.decision_text }}</p>
          <button
            v-if="store.activeDatasetId === dataset.dataset_id"
            type="button"
            @click="store.openMessageContext(m.msg_id, '差异消息的前后文')"
          >
            查看前后文
          </button>
        </article>

        <article
          v-for="i in data?.identities ?? []"
          :key="i.member_key + i.field_type"
          class="card"
        >
          <p class="text"><strong>{{ i.display_name }}</strong> · {{ FIELD_LABELS[i.field_type] }}</p>
          <p v-for="(vals, imp) in i.values_by_import" :key="imp" class="text">
            <span class="meta">{{ importLabel(String(imp)) }}</span>
            {{ vals.length ? vals.join(" / ") : "（空）" }}
          </p>
        </article>

        <article v-for="p in data?.media_paths ?? []" :key="p.md5" class="card">
          <code>{{ p.md5 }}</code>
          <p v-for="(paths, imp) in p.paths_by_import" :key="imp" class="text">
            <span class="meta">
              {{ importLabel(String(imp)) }} · {{
                p.available_by_import[imp] ? "本地文件可用" : "本地文件缺失"
              }}
            </span>
            {{ paths.join("、") }}
          </p>
        </article>

        <p v-if="loading" class="hint">正在读取差异…</p>
        <button v-else-if="data && shown < data.total" type="button" @click="load(shown)">
          再显示 {{ Math.min(PAGE, data.total - shown) }} 条
        </button>
      </div>
    </div>
  </aside>
</template>

<style scoped src="./imports.css"></style>
<style scoped>
.audit-backdrop {
  position: fixed;
  inset: 0;
  z-index: 50;
  display: flex;
  justify-content: flex-end;
  background: rgba(15, 23, 42, 0.36);
}
.audit {
  display: flex;
  flex-direction: column;
  width: min(680px, 96vw);
  height: 100%;
  background: #fff;
}
.audit header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 16px 18px 0;
}
.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 0 18px 12px;
  border-bottom: 1px solid #e2e8f0;
}
.body {
  display: grid;
  gap: 10px;
  align-content: start;
  justify-items: start;
  overflow-y: auto;
  padding: 14px 18px;
}
.card {
  display: grid;
  gap: 6px;
  width: 100%;
  justify-items: start;
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  font-size: 13px;
}
.variant {
  width: 100%;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f8fafc;
}
.variant--active {
  background: #f0fdfa;
  box-shadow: inset 0 0 0 1px #0f766e;
}
.meta {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  font-size: 12px;
  color: #64748b;
}
.text {
  margin: 2px 0 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
