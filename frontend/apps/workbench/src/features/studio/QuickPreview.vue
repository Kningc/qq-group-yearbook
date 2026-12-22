<script setup lang="ts">
/** A short report straight from the current filters, without creating a plan first. */
import { SceneRenderer, type SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { ref } from "vue";
import { api } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useWorkbenchStore } from "../../stores/workbench";

defineEmits<{ (e: "close"): void }>();
type Theme = "yearbook" | "editorial";
const THEMES = [
  { value: "yearbook", label: "纸质年鉴" },
  { value: "editorial", label: "现代纪实" },
];

const store = useWorkbenchStore();
const theme = ref<Theme>("yearbook");
const params = () => ({
  scope: store.filters.interactionScope,
  timezone: store.filters.timezone,
  theme: theme.value,
});
const { data, busy, error, reload } = useDatasetQuery("quick-preview", params, async (id, p) => {
  const bundle = await api.getPreviewBundle(id, p.scope, p.timezone, p.theme);
  return bundle as unknown as SceneBundle;
});

function download(): void {
  if (!store.activeDatasetId) return;
  const { scope, timezone, theme: themeId } = params();
  const link = document.createElement("a");
  link.href = api.previewHtmlUrl(store.activeDatasetId, scope, timezone, themeId);
  link.download = "qq-group-yearbook-preview.html";
  link.click();
}
</script>

<template>
  <ModalDialog title="快速预览" wide @close="$emit('close')">
    <p class="note">不用新建报告，直接看一份简版。账号和隐藏的成员不会出现，下载后断网也能打开。</p>
    <el-segmented v-model="theme" :options="THEMES" aria-label="主题" />
    <ErrorNotice :message="error" :retry="reload" />
    <el-skeleton v-if="!data && busy" animated :rows="8" />
    <SceneRenderer v-if="data" :bundle="data" :allow-theme-switch="false" />
    <template #actions>
      <el-button @click="$emit('close')">关闭</el-button>
      <el-button type="primary" :disabled="!data" @click="download">下载 HTML</el-button>
    </template>
  </ModalDialog>
</template>
