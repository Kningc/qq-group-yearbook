<script setup lang="ts">
/** A thumbnail from the export folder, or a quiet placeholder when the file is not there. */
import { useWorkbenchStore } from "../../stores/workbench";
import { api } from "../api/client";

defineProps<{ md5: string; alt: string; size: number }>();
const store = useWorkbenchStore();
</script>

<template>
  <el-image
    v-if="store.activeGroupId"
    :key="md5"
    :src="api.assetThumbnailUrl(store.activeGroupId, md5, size > 100 ? 320 : 160)"
    :alt="alt"
    fit="contain"
    lazy
    class="sticker"
    :style="{ width: `min(${size}px, 100%)`, height: `${size}px` }"
  >
    <template #error><span class="missing">{{ size > 60 ? "本地没有这张图" : "无图" }}</span></template>
  </el-image>
</template>

<style scoped>
.sticker {
  flex: none;
  border-radius: 6px;
  background: var(--fill);
}
.missing {
  display: grid;
  place-items: center;
  height: 100%;
  color: var(--ink-3);
  font-size: 12px;
  text-align: center;
}
</style>
