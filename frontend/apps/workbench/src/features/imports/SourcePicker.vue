<script setup lang="ts">
/** Folder browser for picking an export. The server lists names, because a page cannot see paths. */
import { onMounted, ref } from "vue";
import { api, type SourceBrowseResponse } from "../../shared/api/client";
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
    <div v-if="folder" class="picker">
      <div class="shortcuts">
        <button v-for="s in folder.shortcuts" :key="s.path" type="button" @click="open(s.path)">
          {{ s.label }}
        </button>
      </div>
      <div class="where">
        <button
          type="button"
          :disabled="!folder.parent || loading"
          @click="folder.parent && open(folder.parent)"
        >
          上一级
        </button>
        <code>{{ folder.path }}</code>
      </div>
      <p v-if="error" class="picker-error" role="alert">{{ error }}</p>
      <p v-if="folder.is_export" class="picker-ok">
        这就是一份导出目录。
        <button type="button" class="btn-primary" @click="emit('pick', folder.path)">
          使用这个目录
        </button>
      </p>
      <ul class="entries" :aria-busy="loading">
        <li v-for="e in folder.entries" :key="e.path">
          <button v-if="e.kind === 'folder'" type="button" class="entry" @click="open(e.path)">
            <span aria-hidden="true">📁</span> {{ e.name }}
          </button>
          <button v-else type="button" class="entry entry--pick" @click="emit('pick', e.path)">
            <span aria-hidden="true">{{ e.kind === "export" ? "🗂️" : "📄" }}</span> {{ e.name }}
            <small>{{ e.kind === "export" ? "导出目录，点击选用" : "JSON 文件，点击选用" }}</small>
          </button>
        </li>
        <li v-if="!folder.entries.length" class="none">这里没有文件夹或 JSON 文件。</li>
      </ul>
      <p v-if="folder.truncated" class="none">内容太多，只显示了前 500 项。</p>
    </div>
    <p v-else-if="error" class="picker-error" role="alert">{{ error }}</p>
    <p v-else class="none">正在读取…</p>
  </ModalDialog>
</template>

<style scoped>
.shortcuts,
.where {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.where code {
  overflow-wrap: anywhere;
  font-size: 12px;
  color: #475569;
}
button {
  min-height: 32px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #fff;
  font-size: 13px;
  cursor: pointer;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.btn-primary {
  background: #0f766e;
  border-color: #0f766e;
  color: #fff;
}
.entries {
  list-style: none;
  height: 46vh;
  margin: 0;
  padding: 4px;
  overflow-y: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
.entries .entry {
  width: 100%;
  border: 0;
  text-align: left;
  overflow-wrap: anywhere;
}
.entries .entry:hover,
.entries .entry:focus-visible {
  background: #f1f5f9;
}
.entry--pick {
  font-weight: 600;
}
.entry small {
  margin-left: 6px;
  font-weight: 400;
  color: #0f766e;
}
.none {
  padding: 10px;
  font-size: 13px;
  color: #64748b;
}
.picker-error {
  font-size: 13px;
  color: #b91c1c;
}
.picker-ok {
  font-size: 13px;
  color: #166534;
}
</style>
