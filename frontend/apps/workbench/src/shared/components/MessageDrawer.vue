<script setup lang="ts">
/** Original messages behind any number, opened over the current page. */
import { ArrowLeft } from "@element-plus/icons-vue";
import { computed, nextTick, useTemplateRef, watch } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import ErrorNotice from "./ErrorNotice.vue";
import MessageItem from "./MessageItem.vue";

const store = useWorkbenchStore();
const drawer = computed(() => store.drawer);
const left = computed(() => (drawer.value.targetId ? 0 : drawer.value.total - drawer.value.messages.length));

const content = useTemplateRef<HTMLElement>("content");
const scroller = () => content.value?.closest<HTMLElement>(".el-drawer__body") ?? null;
let listPosition = 0;

watch(
  () => store.listBehind,
  (list) => {
    if (list) listPosition = scroller()?.scrollTop ?? 0;
  },
  { flush: "sync" },
);
/** Start at the chosen message; coming back, continue where the list was left. */
watch(
  () => drawer.value.messages,
  async (messages, before) => {
    // A longer list is the same list with more loaded: stay where the reader is.
    if (!messages.length || (before.length && messages[0] === before[0])) return;
    await nextTick();
    const box = scroller();
    if (!box) return;
    const target = content.value?.querySelector<HTMLElement>(".message--target");
    if (target) {
      const offset = target.getBoundingClientRect().top - box.getBoundingClientRect().top;
      box.scrollTop += offset - box.clientHeight / 3;
    } else {
      box.scrollTop = listPosition;
    }
    if (!store.listBehind) listPosition = 0;
  },
);
</script>

<template>
  <el-drawer
    class="message-drawer"
    :model-value="drawer.open"
    :title="drawer.title || '聊天原文'"
    size="min(600px, 94vw)"
    append-to-body
    @close="store.closeDrawer()"
  >
    <div ref="content">
      <el-button v-if="store.listBehind" link type="primary" :icon="ArrowLeft" @click="store.backToList()">
        回到“{{ store.listBehind.title }}”
      </el-button>
      <el-skeleton v-if="drawer.loading" animated :rows="8" />
      <template v-else>
        <ErrorNotice :message="drawer.error" />
        <p v-if="drawer.targetId" class="note">前后各 10 条，底色标出的是你点开的那条。</p>
        <p v-else-if="drawer.messages.length" class="note message-drawer__count">
          共 {{ drawer.total.toLocaleString() }} 条<template v-if="left > 0">，先显示 {{ drawer.messages.length }} 条</template>
        </p>
        <el-empty v-if="!drawer.messages.length && !drawer.error" description="这个范围内没有可以显示的消息" />
        <MessageItem
          v-for="msg in drawer.messages"
          :key="msg.msg_id"
          :message="msg"
          :target="msg.msg_id === drawer.targetId"
          :highlight="drawer.highlight"
        />
        <el-button v-if="left > 0" class="message-drawer__more" :loading="drawer.loadingMore" @click="store.loadMoreMessages()">
          再显示 {{ Math.min(50, left) }} 条
        </el-button>
      </template>
    </div>
  </el-drawer>
</template>

<style>
.message-drawer .el-drawer__header {
  margin-bottom: 0;
  color: var(--ink);
  font-weight: 650;
}
.message-drawer__more {
  margin-top: 16px;
}
</style>
