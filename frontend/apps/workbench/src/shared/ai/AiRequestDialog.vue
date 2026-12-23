<script setup lang="ts">
/** One request exactly as it leaves this computer. */
import { computed, ref } from "vue";
import { api, type AiRequestResponse } from "../api/client";
import ErrorNotice from "../components/ErrorNotice.vue";
import ModalDialog from "../components/ModalDialog.vue";
import { errorText } from "../labels";

const props = defineProps<{ jobId: string; batchId: string }>();
defineEmits<{ (e: "close"): void }>();

const request = ref<AiRequestResponse | null>(null);
const error = ref<string | null>(null);
const NAMES: Record<string, string> = { system: "写作要求", user: "发送的内容", assistant: "模型的回答" };
const messages = computed(() =>
  ((request.value?.body.messages ?? []) as { role: string; content: unknown }[]).map((m) => ({
    role: NAMES[m.role] ?? m.role,
    text:
      typeof m.content === "string"
        ? m.content
        : (m.content as { type: string; text?: string }[])
            .map((p) => (p.type === "text" ? p.text : "〔图片〕"))
            .join("\n"),
  })),
);
api
  .getAiRequest(props.jobId, props.batchId)
  .then((r) => (request.value = r))
  .catch((err: unknown) => (error.value = errorText(err)));
</script>

<template>
  <ModalDialog wide :title="request ? `发送的内容：${request.label}` : '发送的内容'" @close="$emit('close')">
    <ErrorNotice :message="error" />
    <el-skeleton v-if="!request && !error" animated :rows="8" />
    <template v-if="request">
      <p class="note">
        发到 {{ request.base_url }}，模型 {{ request.model }}。成员已换成代号，账号、联系方式和链接参数已遮蔽。
      </p>
      <section v-for="(m, i) in messages" :key="i">
        <h3 class="subhead">{{ m.role }}</h3>
        <pre tabindex="0">{{ m.text }}</pre>
      </section>
      <div v-if="request.images?.length" class="cluster">
        <img v-for="(img, i) in request.images" :key="img.md5" :src="img.data_uri" :alt="`发送的图片 ${i + 1}`">
      </div>
    </template>
  </ModalDialog>
</template>

<style scoped>
pre {
  max-height: 340px;
  margin: 6px 0 0;
  padding: 12px 14px;
  overflow: auto;
  border-radius: 6px;
  background: var(--fill);
  font: 13px/1.7 ui-monospace, SFMono-Regular, Menlo, monospace;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
img {
  width: 104px;
  height: 104px;
  border-radius: 6px;
  background: var(--fill);
  object-fit: contain;
}
</style>
