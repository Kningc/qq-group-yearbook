<script setup lang="ts">
/** Folder browser for picking an export. The server lists names, because a page cannot see paths. */
import { Document, Folder, FolderChecked, Top } from "@element-plus/icons-vue";
import { onMounted, ref } from "vue";
import { api, type SourceBrowseResponse } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import { errorText } from "../../shared/labels";

const props = defineProps<{ initialPath: string }>();
const emit = defineEmits<{ (e: "close"): void; (e: "pick", path: string): void }>();

const folder = ref<SourceBrowseResponse | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);

async function open(path?: string): Promise<boolean> {
  loading.value = true;
  error.value = null;
  try {
    folder.value = await api.browseSources(path);
    return true;
  } catch (err) {
    error.value = errorText(err);
    return false;
  } finally {
    loading.value = false;
  }
}

onMounted(async () => {
  // A half-typed path should not keep the picker from opening.
  if (props.initialPath && (await open(props.initialPath))) return;
  await open();
});
</script>

<template>
  <ModalDialog title="选择导出文件" wide @close="emit('close')">
    <template v-if="folder">
      <div class="cluster">
        <el-button v-for="s in folder.shortcuts" :key="s.path" size="small" @click="open(s.path)">{{ s.label }}</el-button>
      </div>
      <div class="cluster where">
        <el-button size="small" :icon="Top" :disabled="!folder.parent || loading" @click="folder.parent && open(folder.parent)">
          上一级
        </el-button>
        <code>{{ folder.path }}</code>
      </div>
      <ErrorNotice :message="error" />
      <el-alert v-if="folder.is_export" type="success" show-icon :closable="false">
        <template #title>
          这就是一份导出目录。
          <el-button link type="primary" @click="emit('pick', folder.path)">使用这个目录</el-button>
        </template>
      </el-alert>
      <ul class="entries" :aria-busy="loading">
        <li v-for="e in folder.entries" :key="e.path">
          <button v-if="e.kind === 'folder'" type="button" class="entry" @click="open(e.path)">
            <el-icon><Folder /></el-icon>{{ e.name }}
          </button>
          <button v-else type="button" class="entry entry--pick" @click="emit('pick', e.path)">
            <el-icon><component :is="e.kind === 'export' ? FolderChecked : Document" /></el-icon>{{ e.name }}
            <small>{{ e.kind === "export" ? "导出目录，点击选用" : "点击选用" }}</small>
          </button>
        </li>
        <li v-if="!folder.entries.length" class="note none">这里没有文件夹或 JSON 文件。</li>
      </ul>
      <p v-if="folder.truncated" class="note">内容太多，只显示了前 500 项。</p>
    </template>
    <ErrorNotice v-else-if="error" :message="error" />
    <el-skeleton v-else animated :rows="6" />
  </ModalDialog>
</template>

<style scoped>
.where code {
  overflow-wrap: anywhere;
  color: var(--ink-2);
}
.entries {
  height: 42vh;
  margin: 0;
  padding: 4px;
  overflow-y: auto;
  border: 1px solid var(--line);
  border-radius: 8px;
  list-style: none;
}
.entry {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 7px 10px;
  border: 0;
  border-radius: 6px;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.entry:hover,
.entry:focus-visible {
  background: var(--fill);
}
.entry--pick {
  font-weight: 600;
}
.entry small {
  color: var(--accent);
  font-size: 13px;
  font-weight: 400;
}
.none {
  padding: 10px;
}
</style>
