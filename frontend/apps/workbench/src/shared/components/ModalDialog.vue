<script setup lang="ts">
/** A dialog that exists only while it is open; the parent removes it on `close`. */
defineProps<{ title: string; wide?: boolean }>();
const emit = defineEmits<{ (e: "close"): void }>();
</script>

<template>
  <el-dialog
    :model-value="true"
    :title="title"
    :width="wide ? 'min(920px, 94vw)' : 'min(560px, 94vw)'"
    align-center
    @close="emit('close')"
  >
    <div class="stack dialog-body"><slot /></div>
    <template v-if="$slots.actions" #footer>
      <div class="cluster dialog-actions"><slot name="actions" /></div>
    </template>
  </el-dialog>
</template>

<style scoped>
.dialog-body {
  max-height: 68vh;
  margin: 0 -8px;
  padding: 2px 8px;
  overflow-y: auto;
}
.dialog-actions {
  justify-content: flex-end;
}
</style>
