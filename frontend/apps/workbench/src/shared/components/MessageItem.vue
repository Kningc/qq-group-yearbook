<script setup lang="ts">
/** One original message, shown the same way in the drawer, search results, and pair pages. */
import { computed } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import type { PresentedMessageDto } from "../api/client";
import { useMembers } from "../composables/useMembers";
import { formatTs } from "../time";
import MemberName from "./MemberName.vue";

const props = defineProps<{ message: PresentedMessageDto; target?: boolean; highlight?: string[] }>();
const store = useWorkbenchStore();
const member = useMembers();

/** The text cut at every searched word; odd positions are the words themselves. */
const parts = computed(() => {
  const text = props.message.rendered_text || "[非文本消息]";
  const words = (props.highlight ?? []).filter(Boolean);
  if (!words.length) return [text];
  const pattern = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  return text.split(new RegExp(`(${pattern})`, "giu"));
});
</script>

<template>
  <article class="message" :class="{ 'message--target': target }">
    <header>
      <strong><MemberName :member="member(message.member_key, message.sender_display_name)" /></strong>
      <time>{{ formatTs(message.ts_ms, store.filters.timezone) }}</time>
      <el-button
        v-if="!target"
        link
        type="primary"
        size="small"
        @click="store.openMessageContext(message.msg_id)"
      >
        前后文
      </el-button>
    </header>
    <p><template v-for="(part, i) in parts" :key="i"><mark v-if="i % 2">{{ part }}</mark><template v-else>{{ part }}</template></template></p>
  </article>
</template>

<style scoped>
.message {
  padding: 12px 0;
  border-bottom: 1px solid var(--line);
}
.message--target {
  margin: 0 -12px;
  padding: 12px;
  border-radius: 6px;
  background: var(--accent-soft);
}
header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 10px;
}
time {
  color: var(--ink-3);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
header .el-button {
  margin-left: auto;
}
p {
  margin: 4px 0 0;
  font-size: 15px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
mark {
  border-radius: 2px;
  background: #ffe7b8;
  color: inherit;
}
</style>
