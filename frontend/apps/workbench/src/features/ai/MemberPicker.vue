<script setup lang="ts">
import type { MemberDto } from "../../shared/api/client";

defineProps<{ members: MemberDto[] }>();
const model = defineModel<string>({ required: true });
</script>

<template>
  <label class="field">
    成员
    <select v-model="model">
      <option value="">请选择</option>
      <option
        v-for="m in members.filter((x) => !x.is_bot_confirmed)"
        :key="m.member_key"
        :value="m.member_key"
      >
        {{ m.display_name }}
      </option>
    </select>
  </label>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
