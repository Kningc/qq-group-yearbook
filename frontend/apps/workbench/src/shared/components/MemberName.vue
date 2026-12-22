<script setup lang="ts">
import type { components } from "../../generated/api-types";

type MemberDto = components["schemas"]["MemberDto"];

defineProps<{
  member: Pick<MemberDto, "member_key" | "display_name" | "latest_title" | "is_bot_confirmed">;
}>();
</script>

<template>
  <span class="member-name" :data-member-key="member.member_key">
    <span class="member-name__label">{{ member.display_name }}</span>
    <span v-if="member.latest_title" class="member-name__title">{{ member.latest_title }}</span>
    <span v-if="member.is_bot_confirmed" class="member-name__bot">BOT</span>
  </span>
</template>

<style scoped>
.member-name__title,
.member-name__bot {
  margin-left: 6px;
  font-size: 0.86em;
  color: #64748b;
}
</style>
