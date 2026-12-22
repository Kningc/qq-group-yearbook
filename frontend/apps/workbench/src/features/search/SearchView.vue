<script setup lang="ts">
import { ref, watch } from "vue";
import { api, type DatasetSearchResponse } from "../../shared/api/client";
import MemberName from "../../shared/components/MemberName.vue";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();

const query = ref("");
const hasImage = ref<boolean | null>(null);
const hasReply = ref<boolean | null>(null);
const hasFile = ref<boolean | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);
const result = ref<DatasetSearchResponse | null>(null);
const offset = ref(0);
const limit = 50;
let searchSeq = 0;

watch(
  () => store.activeDatasetId,
  () => {
    searchSeq += 1;
    result.value = null;
    error.value = null;
    loading.value = false;
    offset.value = 0;
  },
);

async function runSearch(resetOffset = true): Promise<void> {
  if (!store.activeDatasetId) return;
  if (resetOffset) offset.value = 0;
  const seq = ++searchSeq;
  const targetDatasetId = store.activeDatasetId;
  loading.value = true;
  error.value = null;
  try {
    const f = store.activeFilterParams();
    const resp = await api.searchMessages(targetDatasetId, {
      q: query.value,
      member_keys: f.member_keys,
      start_ts_ms: f.start_ts_ms,
      end_ts_ms: f.end_ts_ms,
      elem_types: f.elem_types,
      has_image: hasImage.value,
      has_reply: hasReply.value,
      has_file: hasFile.value,
      interaction_scope: f.interaction_scope,
      limit,
      offset: offset.value,
    });
    if (seq !== searchSeq || store.activeDatasetId !== targetDatasetId) return;
    result.value = resp;
  } catch (err) {
    if (seq !== searchSeq || store.activeDatasetId !== targetDatasetId) return;
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === searchSeq) {
      loading.value = false;
    }
  }
}

function nextPage(): void {
  offset.value += limit;
  void runSearch(false);
}

function prevPage(): void {
  offset.value = Math.max(0, offset.value - limit);
  void runSearch(false);
}

function memberFor(mk: string, fallbackName: string) {
  return (
    store.memberMap[mk] ?? {
      member_key: mk,
      display_name: fallbackName,
      latest_title: null,
      is_bot_confirmed: false,
    }
  );
}

function formatTs(tsMs: number): string {
  return new Date(tsMs).toLocaleString("zh-CN", {
    timeZone: store.filters.timezone,
    hour12: false,
  });
}
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <section class="panel">
      <h2>Per-Term 三层中文与 Emoji 组合检索</h2>
      <p class="hint">
        自动按词项路由至 L1 分词 FTS5 / L2 Trigram / L3 原文精确匹配并取结果交集，默认转义 FTS5
        操作符，支持 1–2 字中文、组合 Emoji（如 👨‍👩‍👧‍👦）、标点与大小写/全半角规整。
      </p>

      <form class="search-form" @submit.prevent="runSearch(true)">
        <input
          v-model="query"
          type="text"
          class="search-input"
          placeholder="输入关键词，支持多词组合（如：传播 👨‍👩‍👧‍👦、???、表情包、AND）"
        >
        <button type="submit" class="btn-primary" :disabled="loading">
          {{ loading ? "检索中…" : "检索" }}
        </button>
      </form>

      <div class="sub-filters">
        <label>
          含图：
          <select v-model="hasImage">
            <option :value="null">不限</option>
            <option :value="true">仅含图</option>
            <option :value="false">不含图</option>
          </select>
        </label>
        <label>
          含引用：
          <select v-model="hasReply">
            <option :value="null">不限</option>
            <option :value="true">仅引用回复</option>
            <option :value="false">无引用</option>
          </select>
        </label>
        <label>
          含文件：
          <select v-model="hasFile">
            <option :value="null">不限</option>
            <option :value="true">仅含文件</option>
          </select>
        </label>
      </div>

      <p v-if="error" class="err">{{ error }}</p>

      <div v-if="result" class="plan-bar">
        <span>
          共命中 <strong>{{ result.total.toLocaleString() }}</strong> 条 · 用时
          <strong>{{ result.elapsed_ms }} ms</strong>
        </span>
        <div v-if="result.query_plan.length" class="route-badges">
          <span
            v-for="(term, idx) in result.query_plan"
            :key="`${term.raw}-${idx}`"
            class="route-badge"
          >
            {{ term.raw }} → <code>{{ term.route }}</code>
          </span>
        </div>
      </div>
    </section>

    <section v-if="result" class="panel">
      <div v-if="result.items.length === 0" class="empty">未找到匹配消息。</div>
      <ol v-else class="hit-list">
        <li v-for="msg in result.items" :key="msg.msg_id" class="hit-item">
          <div class="hit-meta">
            <MemberName :member="memberFor(msg.member_key, msg.sender_display_name)" />
            <span class="hit-time">{{ formatTs(msg.ts_ms) }}</span>
            <button
              type="button"
              class="btn-ctx"
              @click="store.openMessageContext(msg.msg_id, '检索命中上下文')"
            >
              查看前后文
            </button>
          </div>
          <p class="hit-body">{{ msg.rendered_text || "[非文本消息]" }}</p>
        </li>
      </ol>

      <div v-if="result.total > limit" class="pager">
        <button type="button" :disabled="offset === 0" @click="prevPage">上一页</button>
        <span>{{ offset + 1 }} – {{ Math.min(offset + limit, result.total) }} / {{ result.total }}</span>
        <button type="button" :disabled="offset + limit >= result.total" @click="nextPage">
          下一页
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.view-stack {
  display: grid;
  gap: 16px;
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
h2 {
  margin: 0 0 8px;
  font-size: 16px;
}
.hint {
  margin: 0 0 12px;
  font-size: 12px;
  color: #64748b;
}
.search-form {
  display: flex;
  gap: 8px;
}
.search-input {
  flex: 1;
  height: 36px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 14px;
}
.btn-primary {
  height: 36px;
  padding: 0 18px;
  background: #0f766e;
  border: 1px solid #0f766e;
  color: #fff;
  border-radius: 8px;
  cursor: pointer;
}
.sub-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin-top: 10px;
  font-size: 12px;
  color: #475569;
}
.sub-filters select {
  margin-left: 4px;
  height: 28px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
}
.plan-bar {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #e2e8f0;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.route-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.route-badge {
  font-size: 12px;
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  color: #0f766e;
  padding: 2px 8px;
  border-radius: 999px;
}
.hit-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 10px;
}
.hit-item {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 12px;
  background: #f8fafc;
}
.hit-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  margin-bottom: 6px;
}
.hit-time {
  color: #64748b;
  margin-left: auto;
}
.btn-ctx {
  border: 1px solid #0f766e;
  background: #fff;
  color: #0f766e;
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 12px;
  cursor: pointer;
}
.hit-body {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 14px;
}
.pager {
  margin-top: 14px;
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 12px;
  font-size: 13px;
}
.err {
  color: #b91c1c;
  font-size: 13px;
}
.empty {
  padding: 28px;
  text-align: center;
  color: #64748b;
}
</style>
