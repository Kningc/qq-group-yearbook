<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";

defineProps<{ title: string; wide?: boolean }>();
const emit = defineEmits<{ (e: "close"): void }>();
const panel = ref<HTMLElement | null>(null);
let previous: Element | null = null;

function onKey(event: KeyboardEvent): void {
  if (event.key === "Escape") emit("close");
}

onMounted(() => {
  previous = document.activeElement;
  document.addEventListener("keydown", onKey);
  panel.value?.focus();
});
onBeforeUnmount(() => {
  document.removeEventListener("keydown", onKey);
  if (previous instanceof HTMLElement) previous.focus();
});
</script>

<template>
  <div class="modal-backdrop" @click.self="emit('close')">
    <div ref="panel" class="modal" :class="{ 'modal--wide': wide }" role="dialog" aria-modal="true" :aria-label="title" tabindex="-1">
      <header class="modal-head">
        <h3>{{ title }}</h3>
        <button type="button" aria-label="关闭" @click="emit('close')">关闭</button>
      </header>
      <div class="modal-body">
        <slot />
      </div>
      <footer class="modal-foot">
        <slot name="actions" />
      </footer>
    </div>
  </div>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 70;
  display: grid;
  place-items: center;
  padding: 16px;
  background: rgba(15, 23, 42, 0.42);
}
.modal {
  width: min(560px, 100%);
  max-height: 90vh;
  overflow-y: auto;
  background: #fff;
  border-radius: 12px;
  outline: none;
}
.modal--wide {
  width: min(920px, 100%);
}
.modal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 18px;
  border-bottom: 1px solid #e2e8f0;
}
.modal-head h3 {
  margin: 0;
  font-size: 16px;
}
.modal-body {
  display: grid;
  gap: 12px;
  padding: 16px 18px;
  font-size: 13px;
  line-height: 1.6;
}
.modal-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  padding: 0 18px 16px;
}
.modal :deep(button) {
  min-height: 32px;
  padding: 4px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #fff;
  font-size: 13px;
  cursor: pointer;
}
.modal :deep(button:disabled) {
  opacity: 0.55;
  cursor: not-allowed;
}
.modal :deep(.btn-primary) {
  background: #0f766e;
  border-color: #0f766e;
  color: #fff;
}
.modal :deep(.btn-danger) {
  border-color: #fecaca;
  color: #b91c1c;
}
.modal :deep(.banner-err) {
  margin: 0;
  color: #b91c1c;
}
</style>
