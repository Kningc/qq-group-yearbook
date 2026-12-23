<script setup lang="ts">
import { SceneRenderer } from "@qq-group-yearbook/recap-renderer";
import { ElMessageBox } from "element-plus";
import { computed, nextTick, ref } from "vue";
import type { InteractionScope } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import { SCOPE_LABELS } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";
import ExportDrawer from "./ExportDrawer.vue";
import PlanEditor from "./PlanEditor.vue";
import QuickPreview from "./QuickPreview.vue";
import { usePlanEditor } from "./usePlanEditor";

const MODES: Record<string, string> = {
  annual: "年度回顾",
  stage: "阶段回顾",
  monthly: "月度回顾",
  short: "精华回顾",
};

const store = useWorkbenchStore();
const editor = usePlanEditor();
const {
  themes, plans, pins, selectedPlanId, activePlan, previewBundle, memberOptions,
  previewThemeId, previewViewMode, previewPersonId,
  draftTitle, draftSubtitle, draftEpilogue, draftModules, draftPersonal, draftAi, draftShowContents, draftPinnedIds, draftPrivacy,
  loading, busy, refreshing, statusNotice, localError, isFrozen, hasUnsavedChanges,
} = editor;

const exporting = ref(false);
const creating = ref(false);
const showBasis = ref(false);
const quickPreview = ref(false);
const newTheme = ref("yearbook");
const newScope = ref<InteractionScope>("all");
const datasetName = computed(
  () => store.datasets.find((d) => d.dataset_id === store.activeDatasetId)?.name ?? "",
);
const views = computed(() => [
  { value: "group", label: "整个群" },
  { value: "personal", label: "个人", disabled: !memberOptions.value.length },
]);
const themeOptions = computed(() => themes.value.map((t) => ({ value: t.id, label: t.name })));

/** What the figures were computed from, so that an old report can be explained later. */
const basis = computed(() => {
  const pin = activePlan.value?.version_pins;
  if (!pin) return [];
  return [
    ["数据范围", pin.dataset_scope_hash],
    ["导入", pin.import_ids.join("、")],
    ["时区", pin.timezone],
    ["筛选", JSON.stringify(pin.filter_preset)],
    ["算法版本", pin.algorithm_version],
    ["词库版本", String(pin.lexicon_version)],
    ["机器人名单版本", String(pin.bot_roster_version)],
    ["AI 文案版本", pin.ai_artifact_version],
    ["主题版本", pin.theme_plan_version],
  ];
});

const editedMember = computed(() =>
  previewViewMode.value === "personal"
    ? (memberOptions.value.find((m) => m.person_id === previewPersonId.value) ?? null)
    : null,
);

/** Follow the editor in the preview, but only while the two are side by side. */
async function showChapter(cardId: string): Promise<void> {
  if (window.matchMedia("(max-width: 1180px)").matches) return;
  await nextTick();
  document.getElementById(`chapter-${cardId}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
}

function startCreate(): void {
  newScope.value = store.filters.interactionScope;
  newTheme.value = previewThemeId.value || "yearbook";
  creating.value = true;
}
async function create(): Promise<void> {
  creating.value = false;
  await editor.create(newTheme.value, newScope.value);
}
async function freeze(): Promise<void> {
  const ok = await ElMessageBox.confirm(
    "冻结后统计和文字都不能再改，导入新数据、改词库也不会影响它。成员改名和隐藏仍会在导出时生效。",
    "冻结这份报告？",
    { confirmButtonText: "冻结", cancelButtonText: "取消" },
  ).catch(() => null);
  if (ok) await editor.freeze();
}
async function remove(): Promise<void> {
  const plan = activePlan.value;
  if (!plan) return;
  const ok = await ElMessageBox.confirm(`“${plan.title}”会被删除，无法恢复。已经导出的文件不受影响。`, "删除这份报告？", {
    type: "warning",
    confirmButtonText: "删除",
    confirmButtonClass: "el-button--danger",
    cancelButtonText: "取消",
  }).catch(() => null);
  if (ok) await editor.remove();
}
async function onMore(command: string): Promise<void> {
  if (command === "sync") await editor.sync();
  else if (command === "basis") showBasis.value = true;
  else if (command === "quick") quickPreview.value = true;
  else await remove();
}
</script>

<template>
  <div class="stack studio">
    <el-skeleton v-if="loading && !activePlan" animated :rows="10" />
    <template v-else-if="!activePlan">
      <ErrorNotice :message="localError" />
      <el-empty description="还没有报告">
        <p class="note start">
          会按记录的天数选择形式：满 300 天是年度回顾，75 天以上是阶段回顾，25 天以上是月度回顾，更短的是精华回顾。
        </p>
        <el-button type="primary" size="large" :disabled="!store.activeDatasetId" @click="startCreate">新建报告</el-button>
        <el-button size="large" :disabled="!store.activeDatasetId" @click="quickPreview = true">先看一份简版</el-button>
      </el-empty>
    </template>

    <template v-else>
      <header class="cluster cluster--between toolbar">
        <div class="cluster">
          <el-select
            :model-value="selectedPlanId ?? undefined"
            aria-label="选择报告"
            class="plans"
            @update:model-value="editor.selectPlan($event)"
          >
            <el-option
              v-for="p in plans"
              :key="p.plan_id"
              :value="p.plan_id"
              :label="`${p.title}${p.status === 'frozen' ? '（已冻结）' : ''}`"
            />
          </el-select>
          <el-tag :type="isFrozen ? 'success' : 'primary'" disable-transitions>{{ isFrozen ? "已冻结" : "编辑中" }}</el-tag>
          <el-tag v-if="hasUnsavedChanges" type="warning" disable-transitions>有改动没保存</el-tag>
          <el-tag v-if="activePlan.source_imports_removed" type="warning" disable-transitions>原来的导入已删除</el-tag>
          <span class="note">{{ MODES[activePlan.period_mode] ?? activePlan.period_mode }}</span>
        </div>
        <div class="cluster">
          <el-button :disabled="busy || !store.activeDatasetId" @click="startCreate">新建报告</el-button>
          <el-dropdown trigger="click" @command="onMore">
            <el-button>更多</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-if="!isFrozen" command="sync">换成最新的统计</el-dropdown-item>
                <el-dropdown-item command="basis">查看统计依据</el-dropdown-item>
                <el-dropdown-item command="quick" :disabled="!store.activeDatasetId">快速预览简版</el-dropdown-item>
                <el-dropdown-item command="remove" divided>删除报告</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <template v-if="!isFrozen">
            <el-button :disabled="busy" @click="freeze">冻结</el-button>
            <el-button :disabled="!hasUnsavedChanges" :loading="busy" @click="editor.save()">保存</el-button>
          </template>
          <el-button type="primary" :disabled="!previewBundle" @click="exporting = true">导出</el-button>
        </div>
      </header>
      <ErrorNotice :message="localError" />
      <el-alert v-if="statusNotice" type="warning" show-icon :closable="false" :title="statusNotice" />

      <div v-if="previewBundle" class="workspace">
        <PlanEditor
          v-model:title="draftTitle"
          v-model:subtitle="draftSubtitle"
          v-model:epilogue="draftEpilogue"
          v-model:modules="draftModules"
          v-model:personal="draftPersonal"
          v-model:show-contents="draftShowContents"
          v-model:ai-content="draftAi"
          :plan="activePlan"
          :bundle="previewBundle"
          :pins="pins"
          :pinned-ids="draftPinnedIds"
          :frozen="isFrozen"
          :member="editedMember"
          :ensure-saved="editor.ensureDraftSaved"
          @toggle-pin="editor.togglePinId"
          @sync="editor.sync()"
          @show="showChapter"
        />
        <section class="stack preview" aria-label="预览">
          <div class="cluster preview-bar">
            <el-segmented v-model="previewViewMode" :options="views" aria-label="预览谁的回顾" />
            <el-select
              v-if="previewViewMode === 'personal'"
              :model-value="previewPersonId ?? undefined"
              filterable
              aria-label="预览哪位成员"
              class="person"
              @update:model-value="previewPersonId = $event"
            >
              <el-option v-for="m in memberOptions" :key="m.person_id" :value="m.person_id" :label="m.display_name" />
            </el-select>
            <el-segmented
              :model-value="previewThemeId"
              :options="themeOptions"
              aria-label="主题"
              @update:model-value="editor.setTheme(String($event))"
            />
            <span v-if="refreshing" class="note" role="status">正在更新预览…</span>
            <template v-else-if="hasUnsavedChanges">
              <span class="note">预览已经是改后的样子，还没保存</span>
              <el-button size="small" type="primary" plain :disabled="busy" @click="editor.save()">保存改动</el-button>
            </template>
          </div>
          <SceneRenderer
            v-loading="busy"
            class="preview-canvas"
            :bundle="{ ...previewBundle, themeId: previewThemeId }"
            :view-mode="previewViewMode"
            :selected-person-id="previewPersonId"
            :allow-theme-switch="false"
            :allow-view-switch="false"
          />
        </section>
      </div>

      <ExportDrawer
        v-if="exporting && previewBundle"
        :plan="activePlan"
        :bundle="previewBundle"
        :themes="themes"
        :member-options="memberOptions"
        :active-theme-id="previewThemeId"
        :draft-privacy="draftPrivacy"
        :busy="busy"
        :ensure-saved="editor.ensureDraftSaved"
        @update:draft-privacy="draftPrivacy = $event"
        @save-privacy="editor.save()"
        @close="exporting = false"
      />
      <ModalDialog v-if="showBasis" title="统计依据" @close="showBasis = false">
        <p class="note">这份报告里的数字按下面的版本算出。冻结后不会再变。</p>
        <el-descriptions :column="1" border>
          <el-descriptions-item v-for="[name, value] in basis" :key="name" :label="name">
            <span class="breakable">{{ value }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </ModalDialog>
    </template>

    <QuickPreview v-if="quickPreview" @close="quickPreview = false" />
    <ModalDialog v-if="creating" title="新建报告" @close="creating = false">
      <p class="note">用“{{ datasetName }}”里的记录生成。</p>
      <el-form label-position="top">
        <el-form-item label="主题">
          <el-radio-group v-model="newTheme">
            <el-radio-button v-for="t in themes" :key="t.id" :value="t.id">{{ t.name }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="互动统计包括">
          <el-select v-model="newScope" aria-label="互动统计包括">
            <el-option v-for="(label, value) in SCOPE_LABELS" :key="value" :value="value" :label="label" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #actions>
        <el-button @click="creating = false">取消</el-button>
        <el-button type="primary" @click="create">生成</el-button>
      </template>
    </ModalDialog>
  </div>
</template>

<style scoped>
.studio {
  gap: 20px;
}
.start {
  margin: 0 auto 16px;
}
.toolbar {
  padding-bottom: 14px;
  border-bottom: 2px solid var(--ink);
}
.plans {
  width: 280px;
}
.person {
  width: 180px;
}
.workspace {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  gap: 32px;
  align-items: start;
}
/* Stays in reach while scrolling: switching members is part of choosing their content. */
.preview-bar {
  position: sticky;
  top: 0;
  z-index: 5;
  padding: 10px 0;
  background: var(--page);
}
.preview-canvas :deep(.chapter) {
  scroll-margin-top: 96px;
}
@media (max-width: 1180px) {
  .workspace {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
