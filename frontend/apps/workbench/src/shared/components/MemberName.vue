<script setup lang="ts">
import type { MemberLabel } from "../composables/useMembers";

/** `plain` leaves the title out where several names share one line. */
defineProps<{ member: MemberLabel; plain?: boolean }>();
</script>

<template>
  <span class="member-name">
    <span class="member-name__label">{{ member.display_name }}</span>
    <span v-if="member.latest_title && !plain" class="member-name__title">{{ member.latest_title }}</span>
    <span v-if="member.is_bot_confirmed" class="member-name__bot">BOT</span>
  </span>
</template>

<style scoped>
.member-name__title,
.member-name__bot {
  margin-left: 6px;
  color: var(--ink-3);
  font-size: 12px;
  font-weight: 400;
}
</style>
