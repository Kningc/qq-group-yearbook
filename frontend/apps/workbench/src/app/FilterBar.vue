<script setup lang="ts">
/** The filters that matter on the current page, and nothing else. */
import { useIsFetching } from "@tanstack/vue-query";
import { computed, reactive, ref, watch } from "vue";
import { SCOPE_LABELS } from "../shared/labels";
import { noFilters, useWorkbenchStore, type Filters } from "../stores/workbench";
import type { FilterKey } from "./pages";

const props = defineProps<{ filters: FilterKey[] }>();
const store = useWorkbenchStore();

const TYPES = [
  { value: "text", label: "文本" },
  { value: "markdown", label: "Markdown" },
  { value: "photo", label: "图片" },
  { value: "sticker", label: "贴纸" },
  { value: "face", label: "QQ 表情" },
  { value: "market_face", label: "商城表情" },
  { value: "json", label: "卡片分享" },
  { value: "forward", label: "合并转发" },
  { value: "file", label: "文件" },
];
const TIMEZONES = [
  { value: "Asia/Shanghai", label: "北京时间" },
  { value: "UTC", label: "UTC" },
  { value: "Asia/Tokyo", label: "东京时间" },
  { value: "America/Los_Angeles", label: "洛杉矶时间" },
];

const has = (key: FilterKey) => props.filters.includes(key);
const members = computed(() => Object.values(store.memberMap));

/** What is being chosen. Nothing is counted again until it is applied. */
const draft = reactive<Filters>({ ...store.filters });
const fields = Object.keys(noFilters()) as (keyof Filters)[];
const revert = () => Object.assign(draft, store.filters);
// Another group clears the member, and a page left behind must not leave a hidden choice.
watch(() => ({ ...store.filters }), revert);
watch(() => props.filters, revert);

const member = computed({
  get: () => draft.memberKey ?? undefined,
  set: (v: string | undefined) => (draft.memberKey = v || null),
});
const type = computed({
  get: () => draft.elemType ?? undefined,
  set: (v: string | undefined) => (draft.elemType = v || null),
});
const dates = computed({
  get: () => (draft.startDate && draft.endDate ? [draft.startDate, draft.endDate] : null),
  set: (v: string[] | null) => {
    draft.startDate = v?.[0] ?? "";
    draft.endDate = v?.[1] ?? "";
  },
});

const pending = computed(() => fields.some((key) => draft[key] !== store.filters[key]));
/** Only counts what is visible here, so the reset button never refers to a hidden filter. */
const changed = computed(() => {
  const none = noFilters();
  const differs = (...keys: (keyof Filters)[]) => keys.some((key) => store.filters[key] !== none[key]);
  return (
    (has("scope") && differs("interactionScope")) ||
    (has("member") && differs("memberKey")) ||
    (has("type") && differs("elemType")) ||
    (has("dates") && differs("startDate", "endDate")) ||
    (has("timezone") && differs("timezone"))
  );
});

/** True from the click until every request it caused has been answered. */
const applying = ref(false);
const requests = useIsFetching();
watch([requests, () => store.loading], ([count, loading]) => {
  if (!count && !loading) applying.value = false;
});
async function apply(next: Filters): Promise<void> {
  applying.value = true;
  await store.applyFilters({ ...next });
  if (!requests.value) applying.value = false;
}
</script>

<template>
  <section class="filters" aria-label="筛选">
    <el-date-picker
      v-if="has('dates')"
      v-model="dates"
      type="daterange"
      value-format="YYYY-MM-DD"
      unlink-panels
      range-separator="至"
      start-placeholder="开始日期"
      end-placeholder="结束日期"
      aria-label="日期"
      class="filters__dates"
    />
    <el-select v-if="has('member')" v-model="member" filterable clearable placeholder="全部成员" aria-label="成员">
      <el-option
        v-for="m in members"
        :key="m.member_key"
        :value="m.member_key"
        :label="m.is_bot_confirmed ? `${m.display_name}（机器人）` : m.display_name"
      />
    </el-select>
    <el-select v-if="has('type')" v-model="type" clearable placeholder="全部消息类型" aria-label="消息类型">
      <el-option v-for="t in TYPES" :key="t.value" v-bind="t" />
    </el-select>
    <el-select v-if="has('scope')" v-model="draft.interactionScope" aria-label="互动范围">
      <el-option v-for="(label, value) in SCOPE_LABELS" :key="value" :value="value" :label="label" />
    </el-select>
    <el-select v-if="has('timezone')" v-model="draft.timezone" aria-label="时区">
      <el-option v-for="t in TIMEZONES" :key="t.value" v-bind="t" />
    </el-select>
    <el-button type="primary" :disabled="!pending && !applying" :loading="applying" @click="apply(draft)">
      {{ applying ? "正在统计" : "应用" }}
    </el-button>
    <span v-if="pending && !applying" class="note">改好后点“应用”</span>
    <el-button v-if="changed && !applying" link type="primary" @click="apply(noFilters())">清除筛选</el-button>
  </section>
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.filters .el-select {
  width: 158px;
}
.filters :deep(.filters__dates) {
  flex: 0 0 270px;
  width: 270px;
}
</style>
