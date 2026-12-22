<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, type AiJobResponse, type VlmCandidateDto } from "../../shared/api/client";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{ enabled: boolean; revision: number }>();
const emit = defineEmits<{ (e: "preview", job: AiJobResponse): void }>();

const store = useWorkbenchStore();
const items = ref<VlmCandidateDto[]>([]);
const picked = ref<string[]>([]);
const busy = ref(false);
const error = ref<string | null>(null);
const notice = ref<string | null>(null);
let seq = 0;

const captioned = computed(() => items.value.filter((i) => i.caption).length);
const selectable = computed(() => items.value.filter((i) => i.has_local && !i.caption));

async function load(): Promise<void> {
  const { activeGroupId: group, activeDatasetId: dataset } = store;
  const mine = ++seq;
  if (!group || !dataset) return;
  error.value = null;
  try {
    const next = await api.listVlmCandidates(group, dataset);
    if (mine !== seq) return;
    items.value = next;
    picked.value = picked.value.filter((m) => selectable.value.some((i) => i.md5 === m));
  } catch (err) {
    if (mine === seq) error.value = errorText(err);
  }
}

async function preview(): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    emit("preview", await api.previewVlm(store.activeGroupId!, store.activeDatasetId!, picked.value));
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function clear(): Promise<void> {
  if (!window.confirm("清空这个群的全部图片说明？统计和榜单不受影响。")) return;
  busy.value = true;
  try {
    const res = await api.clearVlmCache(store.activeGroupId!);
    await load();
    notice.value = `已清空 ${res.removed} 条图片说明。`;
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

watch(() => [store.activeGroupId, store.activeDatasetId, props.revision], load, { immediate: true });
</script>

<template>
  <section class="panel stack">
    <div>
      <h3>图片说明</h3>
      <p class="hint">
        为热门贴纸和图片写一句说明，供叙事参考。相同的图只识别一次。说明单独保存，不会改动任何统计或榜单。
      </p>
    </div>
    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <p v-if="notice" class="banner-ok" role="status">{{ notice }}</p>
    <div class="row">
      <button type="button" class="btn-primary" :disabled="busy || !enabled || !picked.length" @click="preview">
        预览选中的 {{ picked.length }} 张
      </button>
      <button type="button" :disabled="!selectable.length" @click="picked = selectable.slice(0, 24).map((i) => i.md5)">
        选中可识别的图片
      </button>
      <button type="button" class="btn-danger" :disabled="busy || !captioned" @click="clear">
        清空图片说明（{{ captioned }}）
      </button>
    </div>
    <p v-if="!enabled" class="hint">AI 功能未开启，只能查看和清空已有的说明。</p>
    <p v-if="!items.length && !error" class="hint">当前数据集没有热门图片。</p>
    <ul class="grid">
      <li v-for="item in items" :key="item.md5">
        <label>
          <span class="thumb">
            <img
              v-if="item.has_local"
              :src="api.assetThumbnailUrl(store.activeGroupId!, item.md5, 160)"
              :alt="item.caption ?? '热门图片'"
              loading="lazy"
            >
            <span v-else class="hint">本地没有这张图</span>
          </span>
          <span class="check">
            <input
              v-model="picked"
              type="checkbox"
              :value="item.md5"
              :disabled="!item.has_local || Boolean(item.caption)"
            >
            {{ item.kind === "sticker" ? "贴纸" : "图片" }} · {{ item.count }} 次
          </span>
        </label>
        <p v-if="item.caption">
          {{ item.caption }}<span v-if="item.meme_tag" class="tag">{{ item.meme_tag }}</span>
        </p>
      </li>
    </ul>
  </section>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
<style scoped>
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 14px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 13px;
}
.thumb {
  display: grid;
  place-items: center;
  height: 120px;
  margin-bottom: 6px;
  background: #f8fafc;
  border-radius: 8px;
}
.thumb img {
  max-width: 100%;
  max-height: 112px;
  object-fit: contain;
}
.grid p {
  margin: 4px 0 0;
  line-height: 1.5;
}
.grid .tag {
  margin-left: 6px;
}
</style>
