<script setup lang="ts">
/** Choose what one part shows: the selection above, every candidate below. */
import { ArrowLeft } from "@element-plus/icons-vue";
import { computed, ref } from "vue";
import type { BlockChoicesDto } from "../../shared/api/client";
import { selectedCandidates } from "./blockConfig";
import { useMoments } from "../events/useMoments";
import CandidateItem from "./CandidateItem.vue";

const props = defineProps<{
  block: BlockChoicesDto;
  owner: string;
  frozen: boolean;
  /** The report is about the dataset on screen, so the AI may read more of it. */
  readable?: boolean;
}>();
defineEmits<{ (e: "back"): void }>();
/** Keys of the chosen candidates; null follows the ranking. */
const picks = defineModel<string[] | null>({ required: true });

const all = computed(() => props.block.candidates ?? []);
const selected = computed(() => selectedCandidates(props.block, picks.value));
const chosen = computed(() => new Set(selected.value.map((c) => c.key)));
const wide = computed(() => ["moments", "chains"].includes(props.block.id));
const layout = computed(() => (all.value.some((c) => c.md5) ? "tiles" : wide.value ? "rows" : "chips"));
const most = computed(() => Math.min(props.block.shown, all.value.length));
const full = ref(false);

const moments = useMoments(
  computed(() =>
    props.block.id === "moments"
      ? all.value.map((c) => ({ id: c.key, title: c.label, messages: c.count, raw: c }))
      : [],
  ),
);

const status = computed(() => {
  if (!all.value.length) return "这里没有可以挑的内容";
  if (full.value) return `已经满 ${props.block.shown} 个，先拿掉一个再选`;
  if (picks.value === null) return `自动取前 ${selected.value.length} 个，点一下就改成自己选`;
  return selected.value.length ? `${selected.value.length} 个，最多 ${most.value} 个` : "一个都不放，这一块不会出现";
});
const place = (key: string) => all.value.findIndex((c) => c.key === key) + 1;

function toggle(key: string): void {
  full.value = !chosen.value.has(key) && chosen.value.size >= props.block.shown;
  if (full.value) return;
  picks.value = all.value
    .filter((c) => (c.key === key ? !chosen.value.has(key) : chosen.value.has(c.key)))
    .map((c) => c.key);
}
function reset(value: string[] | null): void {
  full.value = false;
  picks.value = value;
}
</script>

<template>
  <section class="stack picker" :aria-label="`挑选${block.label}`">
    <header class="cluster cluster--between">
      <el-button text :icon="ArrowLeft" class="back" @click="$emit('back')">返回</el-button>
      <span v-if="owner" class="note">只影响{{ owner }}的个人页</span>
    </header>
    <h3>{{ block.label }}</h3>

    <div class="cluster cluster--between">
      <h4 class="subhead">已选</h4>
      <div v-if="!frozen" class="cluster">
        <el-button text size="small" :disabled="picks === null" @click="reset(null)">恢复自动</el-button>
        <el-button text size="small" :disabled="!selected.length" @click="reset([])">清空</el-button>
      </div>
    </div>
    <p class="note" :class="{ warn: full }" aria-live="polite">{{ status }}</p>
    <div v-if="selected.length" :class="layout" data-testid="selected">
      <CandidateItem
        v-for="c in selected"
        :key="c.key"
        :item="c"
        :wide="wide"
        :place="place(c.key)"
        selected
        :disabled="frozen"
        @click="toggle(c.key)"
      />
    </div>

    <h4 class="subhead candidates">候选</h4>
    <p class="note">排在前面的更突出。点一下放进去，再点一下拿出来。</p>
    <div v-if="readable && !frozen && moments.unread.value.length">
      <el-button size="small" :loading="moments.busy.value" @click="moments.write">{{ moments.ask.value }}</el-button>
    </div>
    <div :class="layout" data-testid="candidates">
      <CandidateItem
        v-for="(c, i) in all"
        :key="c.key"
        :item="c"
        :wide="wide"
        :place="i + 1"
        :selected="chosen.has(c.key)"
        :disabled="frozen"
        @click="toggle(c.key)"
      />
    </div>
  </section>
</template>

<style scoped>
.picker {
  gap: 10px;
}
.picker h3 {
  margin: 0 0 6px;
  font-size: 18px;
}
.back {
  margin-left: -12px;
}
.warn {
  color: var(--el-color-warning);
}
.candidates {
  margin-top: 14px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(72px, 1fr));
  gap: 8px;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.rows {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 6px;
}
</style>
