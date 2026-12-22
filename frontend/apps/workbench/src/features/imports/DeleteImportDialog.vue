<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api, type DeleteImpactResponse, type ImportRecordDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import { errorText } from "../../shared/labels";

const props = defineProps<{ record: ImportRecordDto }>();
const emit = defineEmits<{
  (e: "close"): void;
  (e: "deleted", deletedFrozenPlans: boolean): void;
}>();

const impact = ref<DeleteImpactResponse | null>(null);
const busy = ref(false);
const error = ref<string | null>(null);

const frozenPlans = computed(() => impact.value?.plans.filter((p) => p.status === "frozen") ?? []);
const draftPlans = computed(() => impact.value?.plans.filter((p) => p.status !== "frozen") ?? []);
const uncertainPlans = computed(() => impact.value?.uncertain_plans ?? []);
const removedDatasets = computed(
  () => impact.value?.datasets.filter((d) => d.remaining_import_count === 0) ?? [],
);
const shrunkDatasets = computed(
  () => impact.value?.datasets.filter((d) => d.remaining_import_count > 0) ?? [],
);

async function load(): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    impact.value = await api.getDeleteImpact(props.record.import_id);
  } catch (err) {
    error.value = `无法读取删除影响，暂不能删除（${errorText(err)}）`;
  } finally {
    busy.value = false;
  }
}

async function confirm(deleteFrozenPlans: boolean): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    await api.deleteImport(props.record.import_id, deleteFrozenPlans);
    emit("deleted", deleteFrozenPlans);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

onMounted(load);
</script>

<template>
  <ModalDialog title="删除这份导入" @close="emit('close')">
    <strong>{{ record.source_label }}</strong>
    <el-skeleton v-if="!impact && !error" animated :rows="4" />
    <template v-if="impact">
      <ul class="impact">
        <li>
          仅这份导入包含的 <strong>{{ impact.exclusive_message_count.toLocaleString() }}</strong>
          条消息会被删除
        </li>
        <li>
          与其他导入共有的 <strong>{{ impact.shared_message_count.toLocaleString() }}</strong>
          条消息会保留，其中 {{ impact.variant_rollback_count.toLocaleString() }} 条回退到其他导入的版本
        </li>
        <li>
          一并移除 {{ impact.exclusive_member_count }} 位仅在此出现的成员，以及
          {{ impact.exclusive_asset_count }} 个仅由此提供的媒体索引
        </li>
        <li v-if="removedDatasets.length">
          数据集会被删除：{{ removedDatasets.map((d) => d.name).join("、") }}
        </li>
        <li v-if="shrunkDatasets.length">
          数据集会移除这份导入并保留其余部分：{{ shrunkDatasets.map((d) => d.name).join("、") }}
        </li>
        <li v-if="draftPlans.length">
          编辑中的报告草稿会一并删除：{{ draftPlans.map((p) => p.title).join("、") }}
        </li>
      </ul>
      <el-alert v-if="frozenPlans.length" type="warning" show-icon :closable="false">
        有 {{ frozenPlans.length }} 份冻结报告引用了这份导入：{{
          frozenPlans.map((p) => p.title).join("、")
        }}。保留时会标注“源导入已移除”。
      </el-alert>
      <el-alert v-if="uncertainPlans.length" type="warning" show-icon :closable="false" data-testid="uncertain-plans">
        有 {{ uncertainPlans.length }} 份旧报告无法确认是否引用了这份导入：{{
          uncertainPlans.map((p) => p.title).join("、")
        }}。它们不会被自动删除，请打开逐份核对；如含需要清除的原文，请单独删除该报告。
      </el-alert>
      <p class="note">磁盘上的原始导出文件不会被改动，需要时可以重新导入。</p>
    </template>
    <ErrorNotice :message="error" />
    <template #actions>
      <el-button @click="emit('close')">取消</el-button>
      <el-button v-if="!impact && error" type="primary" :disabled="busy" @click="load">重试</el-button>
      <template v-if="impact">
        <el-button v-if="frozenPlans.length" type="danger" plain :disabled="busy" @click="confirm(true)">
          删除导入和冻结报告
        </el-button>
        <el-button type="danger" :disabled="busy" @click="confirm(false)">
          {{ frozenPlans.length ? "删除导入，保留冻结报告" : "删除导入" }}
        </el-button>
      </template>
    </template>
  </ModalDialog>
</template>

<style scoped>
.impact {
  display: grid;
  gap: 6px;
  margin: 0;
  padding-left: 18px;
}
</style>
