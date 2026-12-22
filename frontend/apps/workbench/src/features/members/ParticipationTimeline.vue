<script setup lang="ts">
/** Weeks of activity per member; darkness is relative to the busiest week of anyone shown. */
import { computed, ref } from "vue";
import { HEAT } from "../../shared/charts/theme";
import MemberName from "../../shared/components/MemberName.vue";
import { useMembers } from "../../shared/composables/useMembers";
import type { TimelineLane } from "./types";

const props = defineProps<{ lanes: TimelineLane[]; weeks: string[] }>();
const FIRST = 12;
const member = useMembers();
const showAll = ref(false);
const shown = computed(() => (showAll.value ? props.lanes : props.lanes.slice(0, FIRST)));
const max = computed(() => Math.max(1, ...props.lanes.flatMap((l) => l.weekly_counts)));

/** Square root keeps quiet weeks visible next to very loud ones. */
function shade(count: number): string {
  if (!count) return "var(--fill)";
  const share = 18 + 82 * Math.sqrt(count / max.value);
  return `color-mix(in oklab, ${HEAT[5]} ${share}%, ${HEAT[1]})`;
}
</script>

<template>
  <div class="lanes">
    <div v-for="lane in shown" :key="lane.member_key" class="lane">
      <span class="lane__who"><MemberName :member="member(lane.member_key)" plain /></span>
      <span class="lane__weeks">
        <i
          v-for="(count, i) in lane.weekly_counts"
          :key="i"
          :style="{ background: shade(count) }"
          :title="`${weeks[i] ?? `第 ${i + 1} 周`}：${count} 条`"
        />
      </span>
      <span class="note lane__status">{{ lane.status_zh }}</span>
    </div>
    <div class="lane lane--axis note">
      <span />
      <span class="cluster cluster--between"><span>{{ weeks[0] }}</span><span>{{ weeks.at(-1) }}</span></span>
      <span />
    </div>
    <el-button v-if="lanes.length > FIRST" link type="primary" class="more" @click="showAll = !showAll">
      {{ showAll ? "收起" : `显示全部 ${lanes.length} 人` }}
    </el-button>
  </div>
</template>

<style scoped>
.lanes {
  display: grid;
  gap: 5px;
}
.lane {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr) 72px;
  align-items: center;
  gap: 12px;
}
.lane__who {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lane__weeks {
  display: flex;
  gap: 2px;
  height: 22px;
}
.lane__weeks i {
  flex: 1;
  min-width: 0;
  border-radius: 2px;
}
.lane--axis,
.lane__status {
  max-width: none;
}
.more {
  justify-self: start;
  margin-top: 6px;
}
@media (max-width: 640px) {
  .lane {
    grid-template-columns: 96px minmax(0, 1fr);
  }
  .lane > :last-child {
    display: none;
  }
}
</style>
