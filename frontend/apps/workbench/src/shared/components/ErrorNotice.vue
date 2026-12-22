<script setup lang="ts">
defineProps<{ message: string | null; retry?: () => void }>();
</script>

<template>
  <el-alert v-if="message" type="error" show-icon :closable="false">
    <template #title>
      {{ message }}
      <slot>
        <el-button v-if="retry" link type="primary" @click="retry">重试</el-button>
      </slot>
    </template>
  </el-alert>
</template>
