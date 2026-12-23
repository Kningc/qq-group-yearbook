<script setup lang="ts">
/** The switch of the table of contents, in line with the chapters below it. */
defineProps<{ frozen: boolean }>();
const shown = defineModel<boolean>({ required: true });
</script>

<template>
  <div class="chapter" :class="{ 'chapter--off': !shown }">
    <div class="chapter__row">
      <span class="chapter__title">目录<span class="note">封面下面的章节列表，点了能跳过去</span></span>
      <el-switch v-model="shown" size="small" :disabled="frozen" aria-label="显示“目录”" />
    </div>
  </div>
</template>

<style scoped src="./chapters.css"></style>
<style scoped>
.chapter__title {
  display: block;
  cursor: default;
}
</style>
