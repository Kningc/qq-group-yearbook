<script setup lang="ts">
/** Asked once per group: where masked chat may go, and how much of it at a time. */
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { useAiStore } from "../../stores/ai";
import { useWorkbenchStore } from "../../stores/workbench";
import ErrorNotice from "../components/ErrorNotice.vue";
import ModalDialog from "../components/ModalDialog.vue";
import { errorText, formatNumber } from "../labels";

const ai = useAiStore();
const store = useWorkbenchStore();
const router = useRouter();
const busy = ref(false);
const error = ref<string | null>(null);

const wantsImages = computed(() => ai.pending?.kind === "image");
const images = ref(wantsImages.value);
const slot = (id: string) => ai.config?.slots.find((s) => s.slot === id && s.configured) ?? null;
const text = computed(() => slot("ondemand"));
const vision = computed(() => slot("vlm"));
const groupName = computed(
  () => store.groups.find((g) => g.group_id === store.activeGroupId)?.group_name ?? "这个群",
);
/** What has to be set up first, if anything. */
const missing = computed(() => {
  if (!ai.config?.enabled) return "AI 功能还没有开启。先填写你自己的模型服务，再打开开关。";
  if (!text.value) return "还没有填写文字模型的服务地址和模型名。";
  if (wantsImages.value && !vision.value) return "说明图片需要能看图的模型，还没有填写。";
  return null;
});
/** Why it is asked again although it was allowed before. */
const again = computed(() =>
  ai.grant?.granted ? (wantsImages.value ? ai.grant.image_problem : ai.grant.problem) : null,
);

function close(): void {
  ai.pending = null;
}
function setUp(): void {
  close();
  void router.push({ name: "ai" });
}
async function agree(): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    await ai.allow(images.value);
  } catch (err) {
    error.value = errorText(err);
    await ai.loadConfig();
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <ModalDialog v-if="missing" title="先设置 AI" @close="close">
    <p>{{ missing }}</p>
    <template #actions>
      <el-button @click="close">以后再说</el-button>
      <el-button type="primary" @click="setUp">去设置</el-button>
    </template>
  </ModalDialog>
  <ModalDialog v-else :title="`允许 AI 读“${groupName}”的聊天吗`" @close="close">
    <p v-if="again" class="again">{{ again }}。</p>
    <p>同意一次就够了，以后点按钮会直接生成，不再逐次询问。</p>
    <dl>
      <div><dt>发到</dt><dd>{{ text?.base_url }}</dd></div>
      <div><dt>模型</dt><dd>{{ text?.model }}</dd></div>
      <div><dt>单次最多</dt><dd>{{ formatNumber(ai.config?.max_budget_tokens ?? 0) }} token，到了就停</dd></div>
      <div><dt>发什么</dt><dd>和内容有关的聊天片段、统计和表情包说明。群友换成代号，号码、账号、邮箱和链接参数会遮掉，不发群名。</dd></div>
    </dl>
    <el-checkbox v-if="vision" v-model="images" :disabled="wantsImages">
      也可以发送图片给 {{ vision.model }}（{{ vision.base_url }}），用来写图片说明
    </el-checkbox>
    <p class="note">
      换了地址或模型、调高单次上限，或者发现没遮干净的内容时，会再问你。随时可以在“AI 设置”里收回，也能查看每次发了什么。
    </p>
    <ErrorNotice :message="error" />
    <template #actions>
      <el-button @click="close">不同意</el-button>
      <el-button type="primary" :loading="busy" @click="agree">同意并开始</el-button>
    </template>
  </ModalDialog>
</template>

<style scoped>
p {
  margin: 0;
}
dl {
  display: grid;
  gap: 8px;
  margin: 0;
}
dl div {
  display: grid;
  grid-template-columns: 5em minmax(0, 1fr);
}
dt {
  color: var(--ink-3);
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.again {
  font-weight: 600;
}
.el-checkbox {
  height: auto;
  white-space: normal;
}
</style>
