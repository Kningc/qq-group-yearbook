<script setup lang="ts">
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, ref, watch } from "vue";
import { api, type AiJobResponse, type VlmCandidateDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import StickerImage from "../../shared/components/StickerImage.vue";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{ enabled: boolean; revision: number }>();
const emit = defineEmits<{ (e: "preview", job: AiJobResponse): void }>();

const store = useWorkbenchStore();
const items = ref<VlmCandidateDto[]>([]);
const picked = ref<string[]>([]);
const busy = ref(false);
const error = ref<string | null>(null);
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
  const ok = await ElMessageBox.confirm("这个群的全部图片说明都会删除，统计和榜单不受影响。", "清空图片说明？", {
    confirmButtonText: "清空",
    cancelButtonText: "取消",
  }).catch(() => null);
  if (!ok) return;
  busy.value = true;
  try {
    const res = await api.clearVlmCache(store.activeGroupId!);
    await load();
    ElMessage.success(`已清空 ${res.removed} 条图片说明`);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

watch(() => [store.activeGroupId, store.activeDatasetId, props.revision], load, { immediate: true });
</script>

<template>
  <PageSection
    title="图片说明"
    note="给热门贴纸和图片写一句说明，供叙事参考。相同的图只识别一次。说明单独保存，不会改动任何统计。"
  >
    <template #actions>
      <el-button :disabled="!selectable.length" @click="picked = selectable.slice(0, 24).map((i) => i.md5)">
        选中可识别的图片
      </el-button>
      <el-button type="primary" :disabled="!enabled || !picked.length" :loading="busy" @click="preview">
        预览选中的 {{ picked.length }} 张
      </el-button>
      <el-button type="danger" plain :disabled="busy || !captioned" @click="clear">清空图片说明（{{ captioned }}）</el-button>
    </template>
    <ErrorNotice :message="error" />
    <p v-if="!enabled" class="note">AI 功能没有开启，只能查看和清空已有的说明。</p>
    <el-empty v-if="!items.length && !error" description="当前数据集没有热门图片" />
    <el-checkbox-group v-model="picked">
      <ul class="images">
        <li v-for="item in items" :key="item.md5">
          <StickerImage v-if="item.has_local" :md5="item.md5" :alt="item.caption ?? '热门图片'" :size="130" />
          <span v-else class="missing note">本地没有这张图</span>
          <el-checkbox :value="item.md5" :disabled="!item.has_local || Boolean(item.caption)">
            {{ item.kind === "sticker" ? "贴纸" : "图片" }}，{{ item.count }} 次
          </el-checkbox>
          <p v-if="item.caption">
            {{ item.caption }} <el-tag v-if="item.meme_tag" size="small" type="info" disable-transitions>{{ item.meme_tag }}</el-tag>
          </p>
        </li>
      </ul>
    </el-checkbox-group>
  </PageSection>
</template>

<style scoped>
.images {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 20px 16px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.missing {
  display: grid;
  place-items: center;
  height: 130px;
  border-radius: 6px;
  background: var(--fill);
}
.images p {
  margin: 0;
}
</style>
