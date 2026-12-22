<script setup lang="ts">
import { useQuery, useQueryClient } from "@tanstack/vue-query";
import { ElMessage } from "element-plus";
import { computed, reactive, ref } from "vue";
import {
  api,
  type LexiconMutationResponse,
  type LexiconRuleType,
  type LexiconStateResponse,
} from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { useMetrics } from "../../shared/composables/useDatasetQuery";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import type { TopicTrends } from "./types";

const RULES: { value: LexiconRuleType; label: string; hint: string }[] = [
  { value: "merge", label: "合成一个词", hint: "被拆散的词当成一个整体，例如“星灯茶会”。" },
  { value: "split", label: "拆开", hint: "粘在一起的词拆成几个。" },
  { value: "alias", label: "算作同一个词", hint: "不同写法合并统计，例如把“yyds”算作“永远的神”。" },
  { value: "exclude", label: "不统计", hint: "从词频里去掉，搜索原文时仍能找到。" },
];
const ruleName = (type: LexiconRuleType) => RULES.find((r) => r.value === type)?.label ?? type;

const store = useWorkbenchStore();
const cache = useQueryClient();
const topic = useMetrics("topic");
const lexiconKey = computed(() => ["lexicon", store.activeGroupId]);
const lexicon = useQuery<LexiconStateResponse>({
  queryKey: lexiconKey,
  queryFn: ({ queryKey }) => api.getLexicon(queryKey[1] as string),
  enabled: computed(() => Boolean(store.activeGroupId)),
});

const form = reactive({ type: "merge" as LexiconRuleType, source: "", parts: "", target: "" });
const saving = ref(false);
const error = ref<string | null>(null);
const rules = computed(() => lexicon.data.value?.rules ?? []);
const candidates = computed(
  () =>
    (topic.envelope("topic.trends")?.data as unknown as TopicTrends | null)?.proper?.candidates?.slice(0, 20) ?? [],
);
const complete = computed(
  () =>
    Boolean(form.source.trim()) &&
    (form.type !== "split" || Boolean(form.parts.trim())) &&
    (form.type !== "alias" || Boolean(form.target.trim())),
);

/** Every change returns the new lexicon; anything counted from words is then read again. */
async function apply(call: (groupId: string) => Promise<LexiconMutationResponse>, done: string): Promise<boolean> {
  const groupId = store.activeGroupId;
  if (!groupId) return false;
  saving.value = true;
  error.value = null;
  try {
    await call(groupId);
    if (store.activeGroupId !== groupId) return false;
    ElMessage.success(`${done}，相关统计正在更新`);
    void cache.invalidateQueries();
    return true;
  } catch (err) {
    if (store.activeGroupId === groupId) error.value = errorText(err);
    return false;
  } finally {
    saving.value = false;
  }
}

function add(type: LexiconRuleType, term: string, parts: string[] = [], target: string | null = null) {
  return apply(
    (id) =>
      api.addLexiconRule(id, {
        rule_type: type,
        source_term: term,
        target_terms: parts,
        canonical_term: target,
      }),
    `已添加“${term}”`,
  );
}
async function submit(): Promise<void> {
  const parts = form.type === "split" ? form.parts.split(/[\s,，/]+/).filter(Boolean) : [];
  const target = form.type === "alias" ? form.target.trim() : null;
  if (await add(form.type, form.source.trim(), parts, target)) {
    Object.assign(form, { source: "", parts: "", target: "" });
  }
}
</script>

<template>
  <div class="page-stack">
    <PageSection title="添加规则" note="分词不准时在这里纠正。规则按群保存，只影响和词有关的统计。">
      <ErrorNotice :message="error ?? (lexicon.error.value ? errorText(lexicon.error.value) : null)" />
      <form class="stack" @submit.prevent="submit">
        <el-radio-group v-model="form.type" aria-label="规则类型">
          <el-radio-button v-for="r in RULES" :key="r.value" :value="r.value">{{ r.label }}</el-radio-button>
        </el-radio-group>
        <p class="note">{{ RULES.find((r) => r.value === form.type)?.hint }}</p>
        <div class="cluster">
          <el-input v-model="form.source" class="term" placeholder="词" aria-label="词" />
          <el-input
            v-if="form.type === 'split'"
            v-model="form.parts"
            class="term"
            placeholder="拆成哪些词，用空格隔开"
            aria-label="拆成哪些词"
          />
          <el-input
            v-if="form.type === 'alias'"
            v-model="form.target"
            class="term"
            placeholder="算作哪个词"
            aria-label="算作哪个词"
          />
          <el-button native-type="submit" type="primary" :disabled="!complete" :loading="saving">添加</el-button>
        </div>
      </form>
    </PageSection>

    <div class="columns">
      <PageSection title="可能是新词" note="经常连在一起出现、但词典里没有的词。">
        <el-table v-if="candidates.length" :data="candidates" row-key="term" data-testid="new-words">
          <el-table-column prop="term" label="词" min-width="110" />
          <el-table-column prop="tf" label="次数" align="right" width="76" />
          <el-table-column prop="unique_users" label="人数" align="right" width="76" />
          <el-table-column label="处理" width="140" align="right">
            <template #default="{ row }">
              <el-button link type="primary" :disabled="saving" @click="add('merge', row.term)">是个词</el-button>
              <el-button link :disabled="saving" @click="add('exclude', row.term)">不统计</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-skeleton v-else-if="topic.busy.value" animated :rows="6" />
        <p v-else class="note">没有发现新词。</p>
      </PageSection>

      <PageSection :title="`已有规则（${rules.length}）`">
        <template #actions>
          <el-button :disabled="saving" @click="apply(api.undoLexicon, '已撤销上一步')">撤销上一步</el-button>
        </template>
        <el-table v-if="rules.length" :data="rules" row-key="rule_id">
          <el-table-column label="规则" min-width="110">
            <template #default="{ row }">{{ ruleName(row.rule_type) }}</template>
          </el-table-column>
          <el-table-column label="内容" min-width="160">
            <template #default="{ row }">
              {{ row.source_term }}<template v-if="row.canonical_term"> → {{ row.canonical_term }}</template><template
                v-if="row.target_terms?.length"
              >
                → {{ row.target_terms.join(" / ") }}
              </template>
            </template>
          </el-table-column>
          <el-table-column width="76" align="right">
            <template #default="{ row }">
              <el-button
                link
                type="danger"
                :disabled="saving"
                @click="apply((id) => api.deleteLexiconRule(id, row.rule_id), '已删除规则')"
              >
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="note">还没有规则。</p>
      </PageSection>
    </div>
  </div>
</template>

<style scoped>
.term {
  width: 240px;
}
</style>
