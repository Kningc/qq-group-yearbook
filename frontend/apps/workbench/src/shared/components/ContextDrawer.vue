<script setup lang="ts">
import { computed } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import MemberName from "./MemberName.vue";

const store = useWorkbenchStore();

const isOpen = computed(() => store.drawerOpen);

function formatTs(tsMs: number): string {
  return new Date(tsMs).toLocaleString("zh-CN", {
    timeZone: store.filters.timezone,
    hour12: false,
  });
}

function memberFor(memberKey: string, fallbackName: string) {
  const found = store.memberMap[memberKey];
  if (found) return found;
  return {
    member_key: memberKey,
    display_name: fallbackName,
    latest_title: null,
    is_bot_confirmed: false,
  };
}
</script>

<template>
  <aside v-if="isOpen" class="drawer-backdrop" @click.self="store.closeDrawer()">
    <div class="drawer-panel">
      <header class="drawer-head">
        <div>
          <h3>{{ store.drawerTitle || "原文上下文预览" }}</h3>
          <p v-if="store.drawerSubtitle" class="drawer-sub">{{ store.drawerSubtitle }}</p>
        </div>
        <button type="button" class="btn-close" @click="store.closeDrawer()">关闭</button>
      </header>

      <div v-if="store.drawerLoading" class="drawer-state">正在加载上下文原文…</div>
      <div v-else-if="store.drawerError" class="drawer-state drawer-error">
        {{ store.drawerError }}
      </div>
      <div v-else-if="store.drawerMessages.length === 0" class="drawer-state">
        该范围内暂无可展示消息
      </div>

      <ol v-else class="drawer-list">
        <li
          v-for="msg in store.drawerMessages"
          :key="msg.msg_id"
          class="drawer-msg"
          :class="{ 'drawer-msg--target': msg.msg_id === store.drawerTargetMsgId }"
        >
          <div class="drawer-msg__meta">
            <MemberName :member="memberFor(msg.member_key, msg.sender_display_name)" />
            <span class="drawer-msg__time">{{ formatTs(msg.ts_ms) }}</span>
          </div>
          <p class="drawer-msg__body">{{ msg.rendered_text || "[非文本消息]" }}</p>
          <div class="drawer-msg__actions">
            <button
              v-if="msg.msg_id !== store.drawerTargetMsgId"
              type="button"
              class="btn-link"
              @click="store.openMessageContext(msg.msg_id, '消息前后文')"
            >
              以本条为中心查看上下文
            </button>
          </div>
        </li>
      </ol>
    </div>
  </aside>
</template>

<style scoped>
.drawer-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.36);
  display: flex;
  justify-content: flex-end;
  z-index: 60;
}
.drawer-panel {
  width: min(560px, 92vw);
  height: 100%;
  background: #ffffff;
  box-shadow: -8px 0 28px rgba(15, 23, 42, 0.16);
  display: flex;
  flex-direction: column;
}
.drawer-head {
  padding: 16px 20px;
  border-bottom: 1px solid #e2e8f0;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.drawer-head h3 {
  margin: 0;
  font-size: 16px;
}
.drawer-sub {
  margin: 4px 0 0;
  font-size: 12px;
  color: #64748b;
}
.btn-close {
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 8px;
  padding: 5px 12px;
  cursor: pointer;
}
.drawer-state {
  padding: 28px 20px;
  color: #64748b;
  font-size: 14px;
}
.drawer-error {
  color: #b91c1c;
}
.drawer-list {
  list-style: none;
  margin: 0;
  padding: 14px 18px;
  overflow-y: auto;
  display: grid;
  gap: 10px;
}
.drawer-msg {
  padding: 10px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #f8fafc;
}
.drawer-msg--target {
  border-color: #0f766e;
  background: #f0fdfa;
  box-shadow: 0 0 0 2px rgba(15, 118, 110, 0.15);
}
.drawer-msg__meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 6px;
}
.drawer-msg__time {
  color: #64748b;
  font-variant-numeric: tabular-nums;
}
.drawer-msg__body {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 14px;
}
.drawer-msg__actions {
  margin-top: 6px;
}
.btn-link {
  background: none;
  border: none;
  padding: 0;
  color: #0f766e;
  font-size: 12px;
  cursor: pointer;
}
</style>
