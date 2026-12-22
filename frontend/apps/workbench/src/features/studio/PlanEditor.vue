<script setup lang="ts">
import { Rank } from "@element-plus/icons-vue";
import type { SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { ref } from "vue";
import { useRouter } from "vue-router";
import { VueDraggable } from "vue-draggable-plus";
import type { PinHighlightDto, RecapModuleDto, RecapPlanDto } from "../../shared/api/client";
import StudioAiPanel from "./StudioAiPanel.vue";
import type { DraftSaveResult } from "./usePlanEditor";

defineProps<{
  plan: RecapPlanDto;
  bundle: SceneBundle;
  pins: PinHighlightDto[];
  pinnedIds: string[];
  frozen: boolean;
  ensureSaved: () => Promise<DraftSaveResult>;
}>();
defineEmits<{ (e: "togglePin", id: string): void; (e: "changed", planId: string): void }>();
const title = defineModel<string>("title", { required: true });
const subtitle = defineModel<string>("subtitle", { required: true });
const epilogue = defineModel<string>("epilogue", { required: true });
const modules = defineModel<RecapModuleDto[]>("modules", { required: true });

const router = useRouter();
const tab = ref<"chapters" | "cover" | "pins" | "ai">("chapters");
const open = ref<string | null>(null);
</script>

<template>
  <aside class="editor" aria-label="编排">
    <el-tabs v-model="tab" stretch>
      <el-tab-pane name="chapters" label="章节" />
      <el-tab-pane name="cover" label="封面" />
      <el-tab-pane name="pins" label="片段" />
      <el-tab-pane name="ai" label="AI 文案" />
    </el-tabs>

    <el-alert
      v-if="(bundle.manualCopyWarnings ?? []).length"
      type="error"
      show-icon
      :closable="false"
      title="你写的文字里可能有不该分享的内容"
    >
      <div v-for="(w, i) in bundle.manualCopyWarnings" :key="i">{{ w }}</div>
    </el-alert>

    <div v-if="tab === 'chapters'" class="stack chapters">
      <p class="note">{{ frozen ? "报告已冻结，不能再改。" : "拖动左边的手柄换顺序，关掉不想要的章节，点标题写自己的话。" }}</p>
      <VueDraggable v-model="modules" :disabled="frozen" handle=".handle" :animation="150">
        <div v-for="mod in modules" :key="mod.id" class="chapter" :class="{ 'chapter--off': mod.auto_omitted || !mod.enabled }">
          <div class="chapter__row">
            <el-icon class="handle" :class="{ 'handle--off': frozen }"><Rank /></el-icon>
            <button
              type="button"
              class="chapter__title"
              :disabled="mod.auto_omitted"
              :aria-expanded="open === mod.id"
              @click="open = open === mod.id ? null : mod.id"
            >
              {{ mod.title }}
              <span v-if="mod.auto_omitted" class="note">数据不够，自动省略：{{ mod.omit_reason || "没有可用的统计" }}</span>
            </button>
            <el-switch
              v-model="mod.enabled"
              size="small"
              :disabled="frozen || mod.auto_omitted"
              :aria-label="`显示“${mod.title}”`"
            />
          </div>
          <el-form v-if="open === mod.id" label-position="top" class="chapter__form" :disabled="frozen">
            <el-form-item label="章节标题"><el-input v-model="mod.title" /></el-form-item>
            <el-form-item label="副标题"><el-input v-model="mod.subtitle" /></el-form-item>
            <el-form-item label="短评">
              <el-input v-model="mod.ai_copy" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }" placeholder="你想对这一章说的话" />
            </el-form-item>
            <el-form-item label="编者按"><el-input v-model="mod.note" placeholder="可以留空" /></el-form-item>
          </el-form>
        </div>
      </VueDraggable>
    </div>

    <el-form v-else-if="tab === 'cover'" label-position="top" :disabled="frozen">
      <el-form-item label="主标题"><el-input v-model="title" /></el-form-item>
      <el-form-item label="副标题"><el-input v-model="subtitle" /></el-form-item>
      <el-form-item label="结语">
        <el-input v-model="epilogue" type="textarea" :autosize="{ minRows: 3, maxRows: 10 }" />
      </el-form-item>
    </el-form>

    <template v-else-if="tab === 'pins'">
      <div v-if="!pins.length" class="stack">
        <p class="note">还没有收藏片段。在“事件与名场面”里看到喜欢的，点“收藏到回顾”。</p>
        <div><el-button @click="router.push({ name: 'events', query: { tab: 'highlights' } })">去挑片段</el-button></div>
      </div>
      <ul v-else class="plain-list plain-list--ruled">
        <li v-for="p in pins" :key="p.pin_id">
          <el-checkbox :model-value="pinnedIds.includes(p.pin_id)" :disabled="frozen" class="pin" @change="$emit('togglePin', p.pin_id)">
            <strong>{{ p.title }}</strong><br><span class="note">{{ p.summary }}</span>
          </el-checkbox>
        </li>
      </ul>
    </template>

    <StudioAiPanel v-else :plan="plan" :ensure-saved="ensureSaved" @changed="$emit('changed', $event)" />
  </aside>
</template>

<style scoped>
.editor {
  position: sticky;
  top: 16px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  align-content: start;
  max-height: calc(100vh - 32px);
  padding-right: 4px;
  overflow-y: auto;
}
.chapters {
  gap: 8px;
}
.chapter {
  border-bottom: 1px solid var(--line);
  background: var(--page);
}
.chapter__row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 46px;
}
.chapter__title {
  flex: 1;
  min-width: 0;
  padding: 10px 0;
  border: 0;
  background: none;
  color: var(--ink);
  font: inherit;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}
.chapter__title:disabled {
  cursor: default;
}
.chapter__title .note {
  display: block;
  font-weight: 400;
}
.chapter--off .chapter__title {
  color: var(--ink-3);
}
.chapter__form {
  padding: 4px 0 6px 26px;
}
.handle {
  color: var(--ink-3);
  cursor: grab;
}
.handle--off {
  visibility: hidden;
}
.pin {
  height: auto;
  align-items: flex-start;
  white-space: normal;
}
@media (max-width: 1180px) {
  .editor {
    position: static;
    max-height: none;
  }
}
</style>
