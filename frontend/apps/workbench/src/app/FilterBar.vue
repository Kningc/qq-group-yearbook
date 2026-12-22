<script setup lang="ts">
/** The filters that matter on the current page, and nothing else. */
import { computed } from "vue";
import type { InteractionScope } from "../shared/api/client";
import { SCOPE_LABELS } from "../shared/labels";
import { useWorkbenchStore } from "../stores/workbench";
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

/** Two-way binding that reads the statistics again after a change. */
function bound<T>(get: () => T, set: (value: T) => void) {
  return computed({
    get,
    set: (value: T) => {
      set(value);
      void store.refreshMetrics();
    },
  });
}
const f = store.filters;
const scope = bound(
  () => f.interactionScope,
  (v: InteractionScope) => (f.interactionScope = v),
);
const member = bound(
  () => f.memberKey ?? undefined,
  (v: string | undefined) => (f.memberKey = v || null),
);
const type = bound(
  () => f.elemType ?? undefined,
  (v: string | undefined) => (f.elemType = v || null),
);
const timezone = bound(
  () => f.timezone,
  (v: string) => (f.timezone = v),
);
const dates = bound(
  () => (f.startDate && f.endDate ? [f.startDate, f.endDate] : null),
  (v: string[] | null) => {
    f.startDate = v?.[0] ?? "";
    f.endDate = v?.[1] ?? "";
  },
);

/** Only counts what is visible here, so the reset button never refers to a hidden filter. */
const changed = computed(
  () =>
    (has("scope") && f.interactionScope !== "all") ||
    (has("member") && Boolean(f.memberKey)) ||
    (has("type") && Boolean(f.elemType)) ||
    (has("dates") && Boolean(f.startDate || f.endDate)) ||
    (has("timezone") && f.timezone !== "Asia/Shanghai"),
);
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
    <el-select v-if="has('scope')" v-model="scope" aria-label="互动范围">
      <el-option v-for="(label, value) in SCOPE_LABELS" :key="value" :value="value" :label="label" />
    </el-select>
    <el-select v-if="has('timezone')" v-model="timezone" aria-label="时区">
      <el-option v-for="t in TIMEZONES" :key="t.value" v-bind="t" />
    </el-select>
    <el-button v-if="changed" link type="primary" @click="store.resetFilters()">清除筛选</el-button>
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
