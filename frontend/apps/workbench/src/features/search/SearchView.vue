<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { api } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MessageItem from "../../shared/components/MessageItem.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useWorkbenchStore } from "../../stores/workbench";

const PAGE_SIZE = 50;
const CONDITIONS = [
  { key: "has_image", label: "图片", yes: "带图片", no: "不带图片" },
  { key: "has_reply", label: "引用", yes: "引用了别人", no: "没有引用" },
  { key: "has_file", label: "文件", yes: "带文件", no: null },
] as const;
type Choice = "yes" | "no" | undefined;

const store = useWorkbenchStore();
const typed = ref("");
const page = ref(1);
/** The words last searched for; null until the first search. */
const query = ref<string | null>(null);
const choices = reactive<Record<(typeof CONDITIONS)[number]["key"], Choice>>({
  has_image: undefined,
  has_reply: undefined,
  has_file: undefined,
});
const flag = (choice: Choice) => (choice ? choice === "yes" : null);

/** Everything that decides which messages match; the page number starts over when it changes. */
const criteria = computed(() => {
  const f = store.activeFilterParams();
  return {
    q: query.value ?? "",
    member_keys: f.member_keys,
    start_ts_ms: f.start_ts_ms,
    end_ts_ms: f.end_ts_ms,
    elem_types: f.elem_types,
    interaction_scope: f.interaction_scope,
    has_image: flag(choices.has_image),
    has_reply: flag(choices.has_reply),
    has_file: flag(choices.has_file),
  };
});
const { data, busy, error, reload } = useDatasetQuery(
  "search",
  () => ({ ...criteria.value, limit: PAGE_SIZE, offset: (page.value - 1) * PAGE_SIZE }),
  api.searchMessages,
  { enabled: () => query.value !== null },
);
const result = computed(() => (query.value === null ? null : (data.value ?? null)));
const words = computed(() => result.value?.query_plan.map((t) => t.raw) ?? []);

watch(
  () => JSON.stringify(criteria.value),
  () => (page.value = 1),
  { flush: "sync" },
);
watch(page, () => window.scrollTo?.({ top: 0 }));
watch(
  () => store.activeDatasetId,
  () => (query.value = null),
  { flush: "sync" },
);
</script>

<template>
  <div class="stack results">
    <form class="stack" @submit.prevent="query = typed.trim()">
      <div class="cluster">
        <el-input
          v-model="typed"
          size="large"
          clearable
          class="words"
          placeholder="关键词，多个词用空格隔开"
          aria-label="关键词"
        />
        <el-button native-type="submit" type="primary" size="large" :loading="busy">搜索</el-button>
      </div>
      <div class="cluster">
        <el-select
          v-for="c in CONDITIONS"
          :key="c.key"
          v-model="choices[c.key]"
          clearable
          :placeholder="`${c.label}不限`"
          :aria-label="c.label"
          class="condition"
        >
          <el-option value="yes" :label="c.yes" />
          <el-option v-if="c.no" value="no" :label="c.no" />
        </el-select>
        <p class="note">会找同时包含所有词的消息。单个字、标点和 Emoji 也能搜，不区分大小写。</p>
      </div>
    </form>

    <ErrorNotice :message="error" :retry="reload" />
    <el-skeleton v-if="busy && !result" animated :rows="8" />
    <section v-if="result" v-loading="busy" aria-label="搜索结果">
      <p class="count"><strong>{{ result.total.toLocaleString() }}</strong> 条消息</p>
      <el-empty v-if="!result.items.length" description="没有找到，换个词或放宽筛选试试" />
      <MessageItem v-for="m in result.items" :key="m.msg_id" :message="m" :highlight="words" />
      <el-pagination
        v-if="result.total > PAGE_SIZE"
        v-model:current-page="page"
        :page-size="PAGE_SIZE"
        :total="result.total"
        layout="prev, pager, next, jumper"
        class="pages"
      />
    </section>
  </div>
</template>

<style scoped>
.results {
  gap: 24px;
  max-width: 860px;
}
.words {
  flex: 1 1 320px;
}
.condition {
  width: 140px;
}
.count {
  margin: 0;
  padding-bottom: 10px;
  border-bottom: 2px solid var(--ink);
}
.pages {
  justify-content: center;
  margin-top: 24px;
}
</style>
