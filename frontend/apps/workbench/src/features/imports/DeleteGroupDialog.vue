<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api, type GroupDto } from "../../shared/api/client";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import { errorText } from "../../shared/labels";

const props = defineProps<{ group: GroupDto }>();
const emit = defineEmits<{ (e: "close"): void; (e: "deleted"): void }>();

const frozen = ref<string[] | null>(null);
const typed = ref("");
const consent = ref(false);
const busy = ref(false);
const error = ref<string | null>(null);
const ready = computed(
  () =>
    frozen.value !== null &&
    typed.value.trim() === props.group.group_name.trim() &&
    (!frozen.value.length || consent.value),
);

onMounted(async () => {
  try {
    const plans = await api.listGroupPlans(props.group.group_id);
    frozen.value = plans.filter((p) => p.status === "frozen").map((p) => p.title);
  } catch (err) {
    error.value = `无法读取这个群的报告，暂不能删除（${errorText(err)}）`;
  }
});

async function remove(): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    await api.deleteGroup(props.group.group_id, consent.value);
    emit("deleted");
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <ModalDialog title="删除整个群的数据" @close="emit('close')">
    <p>
      会从本机删除“{{ group.group_name }}”的全部消息、数据集、报告、词库、成员设置、AI 文案和图片说明，无法恢复。磁盘上的原始导出文件不会被改动。
    </p>
    <label v-if="frozen?.length">
      <input v-model="consent" type="checkbox">
      同时删除 {{ frozen.length }} 份冻结报告：{{ frozen.join("、") }}
    </label>
    <label>
      输入群名以确认
      <input v-model="typed" type="text" :placeholder="group.group_name">
    </label>
    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <template #actions>
      <button type="button" class="btn-danger" :disabled="!ready || busy" @click="remove">
        删除全部数据
      </button>
    </template>
  </ModalDialog>
</template>

<style scoped>
p {
  margin: 0;
}
input[type="text"] {
  display: block;
  width: 100%;
  margin-top: 4px;
  padding: 8px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
}
</style>
