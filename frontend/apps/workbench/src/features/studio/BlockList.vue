<script setup lang="ts">
/** The parts of one chapter: a switch for each, and a way into the picker where there is a choice. */
import { ArrowRight } from "@element-plus/icons-vue";
import type { BlockChoicesDto, RecapBlockConfigDto } from "../../shared/api/client";
import { blockStatus, type BlockConfigs } from "./blockConfig";

const props = defineProps<{ blocks: BlockChoicesDto[]; configs: BlockConfigs; frozen: boolean }>();
defineEmits<{
  (e: "change", blockId: string, change: RecapBlockConfigDto): void;
  (e: "pick", blockId: string): void;
}>();

const isOn = (b: BlockChoicesDto) => props.configs[b.id]?.enabled !== false;
const count = (b: BlockChoicesDto) => b.candidates?.length ?? 0;
const top = (b: BlockChoicesDto) => Math.min(props.configs[b.id]?.limit ?? b.shown, count(b));
</script>

<template>
  <ul class="blocks">
    <li v-for="b in blocks" :key="b.id" :class="{ off: !isOn(b) }">
      <button v-if="b.kind === 'pick' && count(b)" type="button" class="name name--open" @click="$emit('pick', b.id)">
        <span>{{ b.label }}<small>{{ blockStatus(b, configs[b.id]) }}</small></span>
        <el-icon><ArrowRight /></el-icon>
      </button>
      <span v-else class="name">
        <span>{{ b.label }}<small>{{ blockStatus(b, configs[b.id]) }}</small></span>
        <el-select
          v-if="b.kind === 'top' && count(b)"
          :model-value="top(b)"
          size="small"
          class="top"
          :disabled="frozen || !isOn(b)"
          :aria-label="`“${b.label}”放前几名`"
          @update:model-value="$emit('change', b.id, { limit: $event === b.shown ? null : $event })"
        >
          <el-option v-for="n in count(b)" :key="n" :value="n" :label="`前 ${n} 名`" />
        </el-select>
      </span>
      <el-switch
        :model-value="isOn(b)"
        size="small"
        :disabled="frozen"
        :aria-label="`显示“${b.label}”`"
        @update:model-value="$emit('change', b.id, { enabled: Boolean($event) })"
      />
    </li>
  </ul>
</template>

<style scoped>
.blocks {
  margin: 0 0 14px;
  padding: 0;
  list-style: none;
}
.blocks li {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 38px;
}
.blocks li + li {
  border-top: 1px solid var(--line);
}
.name {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}
.name small {
  margin-left: 8px;
  color: var(--ink-3);
  font-size: 13px;
}
.name--open {
  padding: 8px 0;
  border: 0;
  background: none;
  color: var(--accent);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.name--open:hover span {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.off .name {
  color: var(--ink-3);
}
.top {
  flex: none;
  width: 92px;
}
</style>
