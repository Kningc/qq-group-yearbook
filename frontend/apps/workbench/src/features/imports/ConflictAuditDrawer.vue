<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api, type ConflictAuditResponse, type DatasetDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import { errorText, FIELD_LABELS } from "../../shared/labels";
import { formatTs } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

type Category = ConflictAuditResponse["category"];

const props = defineProps<{ dataset: DatasetDto }>();
const emit = defineEmits<{ (e: "close"): void }>();

const PAGE = 50;
const TABS: { id: Category; label: string; hint: string }[] = [
  { id: "message_fact", label: "内容不一致", hint: "同一条消息在各份导入中的内容互相矛盾，例如后来被撤回。" },
  { id: "field_completion", label: "互相补全", hint: "一份导入缺少的字段在另一份中存在，内容并不矛盾。" },
  { id: "identity_observation", label: "名片和头衔", hint: "同一成员在各份导入中的名片、昵称或头衔不同。" },
  { id: "media_path", label: "图片位置", hint: "同一个媒体文件在各份导入中的保存位置或下载地址不同。" },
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
  <el-drawer
    :model-value="true"
    title="导入差异"
    size="min(720px, 96vw)"
    append-to-body
    class="audit"
    @close="emit('close')"
  >
    <div class="stack">
      <p class="note">{{ dataset.name }}，由 {{ dataset.import_ids.length }} 份导入组成</p>
      <el-tabs :model-value="category" @tab-change="select($event as Category)">
        <el-tab-pane v-for="t in TABS" :key="t.id" :name="t.id" :label="`${t.label} ${data ? (data.totals[t.id] ?? 0).toLocaleString() : ''}`" />
      </el-tabs>
      <p class="note">{{ activeHint }}</p>
      <ErrorNotice v-if="error" :message="error" :retry="() => load()" />
      <el-empty v-else-if="!loading && data && shown === 0" description="没有这类差异" />

      <article v-for="m in data?.messages ?? []" :key="m.msg_id" class="item">
        <p class="note">
          {{ formatTs(m.ts_ms, store.filters.timezone) }}<template v-if="m.contradicting_fields.length">，不一致：{{ fieldNames(m.contradicting_fields) }}</template><template
            v-if="m.completing_fields.length"
          >
            ，补全：{{ fieldNames(m.completing_fields) }}
          </template>
        </p>
        <div v-for="v in m.variants" :key="v.variant_hash" class="variant" :class="{ 'variant--active': v.is_effective }">
          <p class="note">
            <el-tag v-if="v.is_effective" size="small" disable-transitions>当前采用</el-tag>
            {{ v.import_ids.map(importLabel).join("、") }}
          </p>
          <p class="text">
            {{ v.sender_display_name }}：{{ v.is_recalled ? "[已撤回]" : v.rendered_text || "[非文本消息]" }}
          </p>
        </div>
        <p class="note">这样选的原因：{{ m.decision_text }}</p>
        <div v-if="store.activeDatasetId === dataset.dataset_id">
          <el-button link type="primary" @click="store.openMessageContext(m.msg_id)">前后文</el-button>
        </div>
      </article>

      <article v-for="i in data?.identities ?? []" :key="i.member_key + i.field_type" class="item">
        <p class="text"><strong>{{ i.display_name }}</strong> 的{{ FIELD_LABELS[i.field_type] }}</p>
        <p v-for="(vals, imp) in i.values_by_import" :key="imp" class="text">
          <span class="note">{{ importLabel(String(imp)) }}</span> {{ vals.length ? vals.join(" / ") : "（空）" }}
        </p>
      </article>

      <article v-for="p in data?.media_paths ?? []" :key="p.md5" class="item">
        <code>{{ p.md5 }}</code>
        <p v-for="(paths, imp) in p.paths_by_import" :key="imp" class="text">
          <span class="note">
            {{ importLabel(String(imp)) }}，{{ p.available_by_import[imp] ? "本地有文件" : "本地没有文件" }}
          </span>
          {{ paths.join("、") }}
        </p>
      </article>

      <el-skeleton v-if="loading" animated :rows="4" />
      <div v-else-if="data && shown < data.total">
        <el-button @click="load(shown)">再显示 {{ Math.min(PAGE, data.total - shown) }} 条</el-button>
      </div>
    </div>
  </el-drawer>
</template>

<style scoped>
.item {
  display: grid;
  gap: 6px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--line);
}
.variant {
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--fill);
}
.variant--active {
  background: var(--accent-soft);
}
.text {
  margin: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
