<script setup lang="ts">
/** Chapters of the group report: order, switches, their parts, and the user's own words. */
import { Rank } from "@element-plus/icons-vue";
import { ref } from "vue";
import { VueDraggable } from "vue-draggable-plus";
import type { CardChoicesDto, RecapBlockConfigDto, RecapModuleDto } from "../../shared/api/client";
import { allOff, withBlock } from "./blockConfig";
import BlockList from "./BlockList.vue";
import ContentsRow from "./ContentsRow.vue";
import ExpandHint from "./ExpandHint.vue";

const props = defineProps<{ cards: CardChoicesDto[]; frozen: boolean }>();
const emit = defineEmits<{ (e: "pick", cardId: string, blockId: string): void; (e: "open", cardId: string): void }>();
const modules = defineModel<RecapModuleDto[]>({ required: true });
const open = defineModel<string | null>("open", { required: true });
const showContents = defineModel<boolean>("showContents", { required: true });

const texts = ref<string[]>([]);
const blocksOf = (id: string) => props.cards.find((c) => c.card_id === id)?.blocks ?? [];

function toggle(id: string): void {
  const opening = open.value !== id;
  open.value = opening ? id : null;
  if (opening) emit("open", id);
}
function change(mod: RecapModuleDto, blockId: string, value: RecapBlockConfigDto): void {
  mod.blocks = withBlock(mod.blocks ?? {}, blockId, value);
}
</script>

<template>
  <div class="stack chapters">
    <p class="note">
      {{ frozen ? "报告已冻结，不能再改。" : "拖动手柄换顺序。展开一章，可以单独开关里面的每一块、挑选内容。" }}
    </p>
    <ContentsRow v-model="showContents" :frozen="frozen" class="contents" />
    <VueDraggable v-model="modules" :disabled="frozen" handle=".handle" :animation="150">
      <div v-for="mod in modules" :key="mod.id" class="chapter" :class="{ 'chapter--off': mod.auto_omitted || !mod.enabled }">
        <div class="chapter__row">
          <el-icon class="handle" :class="{ 'handle--off': frozen }"><Rank /></el-icon>
          <button
            type="button"
            class="chapter__title"
            :disabled="mod.auto_omitted"
            :aria-expanded="open === mod.id"
            @click="toggle(mod.id)"
          >
            <span>
              {{ mod.title }}
              <span v-if="mod.auto_omitted" class="note">数据不够，自动省略：{{ mod.omit_reason || "没有可用的统计" }}</span>
              <span v-else-if="mod.enabled && allOff(blocksOf(mod.id), mod.blocks ?? {}) && !mod.note && !mod.ai_copy" class="note">
                里面的内容都关掉了，这一章不会出现
              </span>
            </span>
            <ExpandHint v-if="!mod.auto_omitted" :open="open === mod.id" />
          </button>
          <el-switch
            v-model="mod.enabled"
            size="small"
            :disabled="frozen || mod.auto_omitted"
            :aria-label="`显示“${mod.title}”`"
          />
        </div>
        <div v-if="open === mod.id" class="chapter__body">
          <BlockList
            v-if="blocksOf(mod.id).length"
            :blocks="blocksOf(mod.id)"
            :configs="mod.blocks ?? {}"
            :frozen="frozen"
            @change="(id, value) => change(mod, id, value)"
            @pick="emit('pick', mod.id, $event)"
          />
          <el-collapse v-model="texts">
            <el-collapse-item :name="mod.id" title="标题和自己写的话">
              <el-form label-position="top" :disabled="frozen">
                <el-form-item label="章节标题"><el-input v-model="mod.title" /></el-form-item>
                <el-form-item label="副标题"><el-input v-model="mod.subtitle" /></el-form-item>
                <el-form-item label="短评">
                  <el-input v-model="mod.ai_copy" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }" placeholder="你想对这一章说的话" />
                </el-form-item>
                <el-form-item label="编者按"><el-input v-model="mod.note" placeholder="可以留空" /></el-form-item>
              </el-form>
            </el-collapse-item>
          </el-collapse>
        </div>
      </div>
    </VueDraggable>
  </div>
</template>

<style scoped src="./chapters.css"></style>
<style scoped>
.handle {
  color: var(--ink-3);
  cursor: grab;
}
.contents {
  padding-left: 26px;
}
.handle--off {
  visibility: hidden;
}
.chapter__body {
  padding-left: 26px;
}
</style>
