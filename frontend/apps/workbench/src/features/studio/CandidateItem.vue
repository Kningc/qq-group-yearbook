<script setup lang="ts">
/** One candidate as a button: a picture, a short word, or a full line for longer text. */
import { Check } from "@element-plus/icons-vue";
import type { BlockCandidateDto } from "../../shared/api/client";
import StickerImage from "../../shared/components/StickerImage.vue";

defineProps<{ item: BlockCandidateDto; selected: boolean; wide: boolean; place: number }>();
</script>

<template>
  <button
    type="button"
    class="item"
    :class="{ 'item--on': selected, 'item--wide': wide, 'item--picture': item.md5 }"
    :aria-pressed="selected"
  >
    <template v-if="item.md5">
      <StickerImage :md5="item.md5" :alt="`第 ${place} 名的表情包`" :size="60" />
      <small>{{ item.count.toLocaleString() }} 次</small>
    </template>
    <template v-else>
      <span>{{ item.label }}</span>
      <span v-if="wide && item.about" class="about">{{ item.about }}</span>
      <small>{{ wide ? item.extra : item.count.toLocaleString() }}</small>
    </template>
    <el-icon v-if="selected" class="tick"><Check /></el-icon>
  </button>
</template>

<style scoped>
.item {
  position: relative;
  display: flex;
  align-items: baseline;
  gap: 6px;
  max-width: 100%;
  padding: 4px 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  background: var(--page);
  color: var(--ink);
  font: inherit;
  text-align: left;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.item:hover {
  border-color: var(--accent);
}
.item--on {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.about {
  display: -webkit-box;
  overflow: hidden;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.6;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.item small {
  color: var(--ink-3);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.item--picture {
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 6px 4px 4px;
}
.item--wide {
  flex-direction: column;
  gap: 0;
  width: 100%;
  padding-right: 28px;
}
.tick {
  align-self: center;
  color: var(--accent);
  font-size: 13px;
}
.item--picture .tick,
.item--wide .tick {
  position: absolute;
  top: 4px;
  right: 4px;
}
.item--picture .tick {
  padding: 3px;
  box-sizing: content-box;
  border-radius: 50%;
  background: var(--accent);
  color: var(--page);
}
.item:disabled {
  cursor: default;
}
</style>
