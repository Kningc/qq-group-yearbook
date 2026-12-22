<script setup lang="ts">
import { SceneRenderer, type SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { computed, ref, watch } from "vue";
import { VueDraggable } from "vue-draggable-plus";
import {
  api,
  type PinHighlightDto,
  type RecapModuleDto,
  type RecapPlanDto,
  type RecapPrivacyOptionsDto,
  type StudioMemberOptionDto,
  type ThemeManifestDto,
} from "../../shared/api/client";
import { useWorkbenchStore } from "../../stores/workbench";
import type { DraftSaveResult } from "./draftSave";
import StudioAiPanel from "./StudioAiPanel.vue";
import StudioExportWizard from "./StudioExportWizard.vue";

const store = useWorkbenchStore();

const themes = ref<ThemeManifestDto[]>([]);
const plans = ref<RecapPlanDto[]>([]);
const pins = ref<PinHighlightDto[]>([]);
const selectedPlanId = ref<string | null>(null);
const activePlan = ref<RecapPlanDto | null>(null);
const previewBundle = ref<SceneBundle | null>(null);
const memberOptions = ref<StudioMemberOptionDto[]>([]);

const previewThemeId = ref<string>("yearbook");
const previewViewMode = ref<"group" | "personal">("group");
const previewPersonId = ref<string | null>(null);

// Local editable draft state for `editing` plans
const draftTitle = ref("");
const draftSubtitle = ref("");
const draftEpilogue = ref("");
const draftModules = ref<RecapModuleDto[]>([]);
const draftPinnedIds = ref<string[]>([]);
const draftPrivacy = ref<RecapPrivacyOptionsDto>({
  anonymous_mode: false,
  enable_personal_views: true,
  embed_stickers: true,
  sticker_max_px: 192,
  embed_max_total_bytes: 1_500_000,
  allow_selected_quotes: true,
  interaction_scope: "all",
});
const expandedModuleId = ref<string | null>(null);

const showExportWizard = ref(false);
const showPinsPanel = ref(false);
const loading = ref(false);
const busy = ref(false);
const statusNotice = ref<string | null>(null);
const localError = ref<string | null>(null);

let loadSeq = 0;

const isFrozen = computed(() => activePlan.value?.status === "frozen");

const hasUnsavedChanges = computed(() => {
  const plan = activePlan.value;
  if (!plan || plan.status === "frozen") return false;
  if (draftTitle.value !== plan.title) return true;
  if (draftSubtitle.value !== plan.subtitle) return true;
  if (draftEpilogue.value !== plan.epilogue) return true;
  if (previewThemeId.value !== plan.theme_id) return true;
  if (JSON.stringify(draftPinnedIds.value) !== JSON.stringify(plan.pinned_ids)) return true;
  if (JSON.stringify(draftPrivacy.value) !== JSON.stringify(plan.privacy_options)) return true;
  if (JSON.stringify(draftModules.value) !== JSON.stringify(plan.modules)) return true;
  return false;
});

function hydrateDraft(plan: RecapPlanDto): void {
  draftTitle.value = plan.title;
  draftSubtitle.value = plan.subtitle;
  draftEpilogue.value = plan.epilogue;
  draftModules.value = plan.modules.map((m) => ({ ...m }));
  draftPinnedIds.value = [...plan.pinned_ids];
  draftPrivacy.value = { ...plan.privacy_options };
  previewThemeId.value = plan.theme_id;
}

async function loadStudioList(): Promise<void> {
  const gid = store.activeGroupId;
  const dsId = store.activeDatasetId;
  if (!gid) {
    plans.value = [];
    activePlan.value = null;
    previewBundle.value = null;
    return;
  }
  const seq = ++loadSeq;
  loading.value = true;
  localError.value = null;
  try {
    const [themeList, planList, pinList] = await Promise.all([
      themes.value.length ? Promise.resolve(themes.value) : api.listThemes(),
      api.listGroupPlans(gid),
      dsId ? api.listPins(dsId) : Promise.resolve([]),
    ]);
    if (seq !== loadSeq || store.activeGroupId !== gid) return;
    themes.value = themeList;
    plans.value = planList;
    pins.value = pinList;

    if (planList.length > 0) {
      const targetId =
        selectedPlanId.value && planList.some((p) => p.plan_id === selectedPlanId.value)
          ? selectedPlanId.value
          : planList[0].plan_id;
      await selectPlan(targetId);
    } else {
      selectedPlanId.value = null;
      activePlan.value = null;
      previewBundle.value = null;
      memberOptions.value = [];
    }
  } catch (err) {
    if (seq !== loadSeq) return;
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function selectPlan(planId: string, overrideTheme?: string | null): Promise<void> {
  selectedPlanId.value = planId;
  busy.value = true;
  localError.value = null;
  try {
    const res = await api.getPlanPreview(planId, overrideTheme ?? null);
    activePlan.value = res.plan;
    previewBundle.value = res.bundle as unknown as SceneBundle;
    const opts = res.member_options ?? [];
    memberOptions.value = opts;
    hydrateDraft(res.plan);
    if (overrideTheme) previewThemeId.value = overrideTheme;
    if (opts.length > 0) {
      if (
        !previewPersonId.value ||
        !opts.some((m) => m.person_id === previewPersonId.value)
      ) {
        previewPersonId.value = opts[0].person_id;
      }
    } else {
      previewPersonId.value = null;
      previewViewMode.value = "group";
    }
  } catch (err) {
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function handleCreatePlan(): Promise<void> {
  const dsId = store.activeDatasetId;
  if (!dsId) return;
  busy.value = true;
  localError.value = null;
  statusNotice.value = null;
  try {
    const created = await api.createPlan(dsId, {
      theme_id: previewThemeId.value || "yearbook",
      timezone: store.filters.timezone,
      privacy_options: {
        ...draftPrivacy.value,
        interaction_scope: store.filters.interactionScope,
      },
    });
    plans.value = [created, ...plans.value];
    statusNotice.value = `已基于周期自适应引擎创建回顾计划「${created.title}」（模式：${created.period_mode}）`;
    await selectPlan(created.plan_id);
  } catch (err) {
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

const REBUILT_NOTICE =
  "数据集的导入或时间窗在草稿创建后改过。为了让新钉选和统计来自同一范围，草稿已按当前数据集重新统计。";

/** The server rebuilds a draft when new excerpts come from an edited dataset. */
function wasRebuilt(before: RecapPlanDto, after: RecapPlanDto): boolean {
  return (
    before.version_pins.dataset_scope_hash !== after.version_pins.dataset_scope_hash &&
    before.privacy_options.interaction_scope === after.privacy_options.interaction_scope
  );
}

async function saveDraftChanges(quiet = false): Promise<DraftSaveResult> {
  const plan = activePlan.value;
  if (!plan || plan.status === "frozen" || !plan.dataset_id) return "saved";
  busy.value = true;
  localError.value = null;
  if (!quiet) statusNotice.value = null;
  try {
    const updated = await api.updatePlan(plan.dataset_id, plan.plan_id, {
      title: draftTitle.value,
      subtitle: draftSubtitle.value,
      epilogue: draftEpilogue.value,
      theme_id: previewThemeId.value,
      modules: draftModules.value,
      pinned_ids: draftPinnedIds.value,
      privacy_options: draftPrivacy.value,
    });
    plans.value = plans.value.map((p) => (p.plan_id === updated.plan_id ? updated : p));
    const rebuilt = wasRebuilt(plan, updated);
    if (rebuilt) {
      statusNotice.value = `${REBUILT_NOTICE}${quiet ? "请核对预览后再继续。" : ""}`;
    } else if (!quiet) {
      statusNotice.value = `已保存编排改动（v${updated.plan_version}），实时预览已刷新。`;
    }
    await selectPlan(updated.plan_id);
    return rebuilt ? "needs-review" : "saved";
  } catch (err) {
    localError.value = err instanceof Error ? err.message : String(err);
    return "failed";
  } finally {
    busy.value = false;
  }
}

async function ensureDraftSaved(): Promise<DraftSaveResult> {
  if (!hasUnsavedChanges.value) return "saved";
  return saveDraftChanges(true);
}

async function handleSavePlan(): Promise<void> {
  await saveDraftChanges(false);
}

async function handleSyncPlan(): Promise<void> {
  const plan = activePlan.value;
  if (!plan || plan.status === "frozen" || !plan.dataset_id) return;
  busy.value = true;
  localError.value = null;
  statusNotice.value = null;
  try {
    const synced = await api.syncPlan(plan.dataset_id, plan.plan_id);
    plans.value = plans.value.map((p) => (p.plan_id === synced.plan_id ? synced : p));
    statusNotice.value = `已同步最新统计快照、词库（v${synced.version_pins.lexicon_version}）与机器人名单（v${synced.version_pins.bot_roster_version}）。`;
    await selectPlan(synced.plan_id);
  } catch (err) {
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function handleFreezePlan(): Promise<void> {
  const plan = activePlan.value;
  if (!plan || plan.status === "frozen" || !plan.dataset_id) return;
  if (hasUnsavedChanges.value) {
    if ((await saveDraftChanges(true)) !== "saved") return;
  }
  const latest = activePlan.value;
  if (!latest || latest.status === "frozen" || !latest.dataset_id) return;
  busy.value = true;
  localError.value = null;
  statusNotice.value = null;
  try {
    const frozen = await api.freezePlan(latest.dataset_id, latest.plan_id);
    plans.value = plans.value.map((p) => (p.plan_id === frozen.plan_id ? frozen : p));
    statusNotice.value = "报告已成功冻结：9 项版本指纹永久锁定，重导时仍将实时应用最新隐私规则。";
    await selectPlan(frozen.plan_id);
  } catch (err) {
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function handleDeletePlan(): Promise<void> {
  const plan = activePlan.value;
  if (!plan) return;
  busy.value = true;
  localError.value = null;
  try {
    if (plan.dataset_id) {
      await api.deletePlan(plan.dataset_id, plan.plan_id);
    } else {
      await api.deletePlanById(plan.plan_id);
    }
    plans.value = plans.value.filter((p) => p.plan_id !== plan.plan_id);
    if (plans.value.length > 0) {
      await selectPlan(plans.value[0].plan_id);
    } else {
      selectedPlanId.value = null;
      activePlan.value = null;
      previewBundle.value = null;
    }
  } catch (err) {
    localError.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

function togglePinId(pinId: string): void {
  if (isFrozen.value) return;
  if (draftPinnedIds.value.includes(pinId)) {
    draftPinnedIds.value = draftPinnedIds.value.filter((id) => id !== pinId);
  } else {
    draftPinnedIds.value = [...draftPinnedIds.value, pinId];
  }
}

function handleThemeChange(themeId: string): void {
  previewThemeId.value = themeId;
  if (previewBundle.value) {
    previewBundle.value = { ...previewBundle.value, themeId };
  }
}

watch(
  () => [store.activeGroupId, store.activeDatasetId],
  () => {
    void loadStudioList();
  },
  { immediate: true },
);
</script>

<template>
  <div v-if="!store.activeGroupId" class="empty-box">请先在「导入与数据集」导入群聊记录。</div>
  <div v-else class="studio-page">
    <!-- Top Plan Selector & Status Bar -->
    <header class="studio-topbar">
      <div class="topbar-left">
        <select
          v-if="plans.length"
          class="plan-select"
          aria-label="选择回顾计划"
          :value="selectedPlanId ?? ''"
          @change="selectPlan(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="p in plans" :key="p.plan_id" :value="p.plan_id">
            {{ p.status === "frozen" ? "🔒 [冻结]" : "✏️ [编辑中]" }}
            {{ p.title }}
            {{ p.source_imports_removed ? " (源导入已移除)" : "" }}
          </option>
        </select>
        <button
          type="button"
          class="btn-primary"
          :disabled="busy || !store.activeDatasetId"
          @click="handleCreatePlan"
        >
          + 新建回顾计划（自动周期适配）
        </button>
      </div>

      <div v-if="activePlan" class="topbar-right">
        <span class="state-badge" :class="isFrozen ? 'state-badge--frozen' : 'state-badge--edit'">
          {{ isFrozen ? "已冻结报告" : `编辑中 · v${activePlan.plan_version}` }}
        </span>
        <span v-if="hasUnsavedChanges" class="state-badge state-badge--warn">
          有未保存改动（冻结/导出时将自动保存）
        </span>
        <span v-if="activePlan.source_imports_removed" class="state-badge state-badge--warn">
          源导入已移除
        </span>

        <select
          class="theme-select"
          aria-label="切换主题"
          :value="previewThemeId"
          @change="handleThemeChange(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="t in themes" :key="t.id" :value="t.id">
            主题：{{ t.name }}
          </option>
        </select>

        <div class="view-switch">
          <button
            type="button"
            :class="{ active: previewViewMode === 'group' }"
            @click="previewViewMode = 'group'"
          >
            群视角
          </button>
          <button
            type="button"
            :disabled="!memberOptions.length"
            :class="{ active: previewViewMode === 'personal' }"
            @click="previewViewMode = 'personal'"
          >
            个人视角 ({{ memberOptions.length }})
          </button>
        </div>

        <button
          v-if="!isFrozen"
          type="button"
          class="btn-secondary"
          :disabled="busy"
          @click="handleSyncPlan"
        >
          一键同步最新数据
        </button>
        <button
          v-if="!isFrozen"
          type="button"
          class="btn-freeze"
          :disabled="busy"
          @click="handleFreezePlan"
        >
          一键冻结报告
        </button>
        <button
          type="button"
          class="btn-ghost"
          @click="showPinsPanel = !showPinsPanel"
        >
          {{ showPinsPanel ? "隐藏 9 项指纹" : "9 项指纹" }}
        </button>
        <button
          type="button"
          class="btn-primary"
          @click="showExportWizard = !showExportWizard"
        >
          {{ showExportWizard ? "关闭导出向导" : "隐私裁剪与四形态导出" }}
        </button>
      </div>
    </header>

    <p v-if="localError" class="banner-err">{{ localError }}</p>
    <p v-if="statusNotice" class="banner-ok">{{ statusNotice }}</p>
    <p v-if="loading" class="muted">正在加载回顾工坊…</p>

    <!-- 9-Pin Provenance Drawer -->
    <section v-if="activePlan && showPinsPanel" class="pins-panel" aria-label="9项版本指纹明细">
      <h4>9 项版本指纹（冻结报告永久锁定）</h4>
      <dl class="pins-dl">
        <div><dt>dataset_scope_hash</dt><dd>{{ activePlan.version_pins.dataset_scope_hash }}</dd></div>
        <div><dt>import_ids</dt><dd>{{ activePlan.version_pins.import_ids.join(", ") }}</dd></div>
        <div><dt>algorithm_version</dt><dd>{{ activePlan.version_pins.algorithm_version }}</dd></div>
        <div><dt>lexicon_version</dt><dd>v{{ activePlan.version_pins.lexicon_version }}</dd></div>
        <div><dt>bot_roster_version</dt><dd>v{{ activePlan.version_pins.bot_roster_version }}</dd></div>
        <div><dt>timezone</dt><dd>{{ activePlan.version_pins.timezone }}</dd></div>
        <div><dt>filter_preset</dt><dd>{{ JSON.stringify(activePlan.version_pins.filter_preset) }}</dd></div>
        <div><dt>ai_artifact_version</dt><dd>{{ activePlan.version_pins.ai_artifact_version }}</dd></div>
        <div><dt>theme_plan_version</dt><dd>{{ activePlan.version_pins.theme_plan_version }}</dd></div>
      </dl>
    </section>

    <!-- Export Wizard -->
    <StudioExportWizard
      v-if="activePlan && previewBundle && showExportWizard"
      :plan="activePlan"
      :bundle="previewBundle"
      :themes="themes"
      :member-options="memberOptions"
      :active-theme-id="previewThemeId"
      :draft-privacy="draftPrivacy"
      :busy="busy"
      :ensure-saved="ensureDraftSaved"
      @update:draft-privacy="draftPrivacy = $event"
      @save-privacy="handleSavePlan"
    />

    <!-- Empty state -->
    <div v-if="!loading && !activePlan" class="empty-box">
      <h3>尚未创建回顾计划</h3>
      <p>新建后会按数据的实际天数选择形式：满 300 天是年度回顾，75 天以上是阶段回顾，25 天以上是月度回顾，更短的是精华回顾。</p>
      <button type="button" class="btn-primary" :disabled="busy || !store.activeDatasetId" @click="handleCreatePlan">
        立即生成首个回顾计划
      </button>
    </div>

    <!-- Main Split Workspace: Left Orchestrator + Right Live Same-Source Preview -->
    <div v-else-if="activePlan && previewBundle" class="studio-split">
      <aside class="orchestrator">
        <div class="orch-section">
          <div class="orch-head">
            <h3>封面与结语文案</h3>
            <span class="mode-chip">{{ activePlan.period_mode }}</span>
          </div>
          <label class="field">
            <span>主标题</span>
            <input v-model="draftTitle" type="text" :disabled="isFrozen">
          </label>
          <label class="field">
            <span>副标题</span>
            <input v-model="draftSubtitle" type="text" :disabled="isFrozen">
          </label>
          <label class="field">
            <span>回顾结语</span>
            <textarea v-model="draftEpilogue" rows="3" :disabled="isFrozen" />
          </label>
        </div>

        <div
          v-if="(previewBundle.manualCopyWarnings ?? []).length"
          class="copy-warn"
          role="alert"
        >
          <strong>隐私关键词提醒：</strong>
          <div v-for="(w, i) in previewBundle.manualCopyWarnings" :key="i">{{ w }}</div>
        </div>

        <div class="orch-section">
          <div class="orch-head">
            <h3>章回模块编排（拖拽排序 &amp; 开关）</h3>
            <small>{{ isFrozen ? "已冻结锁定" : "拖动 ⋮⋮ 排序" }}</small>
          </div>

          <VueDraggable
            v-model="draftModules"
            :disabled="isFrozen"
            handle=".drag-handle"
            class="module-list"
          >
            <div
              v-for="mod in draftModules"
              :key="mod.id"
              class="mod-item"
              :class="{ 'mod-item--omitted': mod.auto_omitted }"
            >
              <div class="mod-row">
                <span class="drag-handle" title="拖拽调整章节顺序">⋮⋮</span>
                <input
                  v-model="mod.enabled"
                  type="checkbox"
                  :disabled="isFrozen || mod.auto_omitted"
                >
                <div class="mod-meta">
                  <strong>{{ mod.title }}</strong>
                  <small v-if="mod.auto_omitted" class="omit-tag">
                    自动省略：{{ mod.omit_reason || mod.availability }}
                  </small>
                  <small v-else>{{ mod.id }}</small>
                </div>
                <button
                  v-if="!mod.auto_omitted"
                  type="button"
                  class="mini-btn"
                  @click="expandedModuleId = expandedModuleId === mod.id ? null : mod.id"
                >
                  {{ expandedModuleId === mod.id ? "收起" : "文案" }}
                </button>
              </div>

              <div v-if="expandedModuleId === mod.id" class="mod-editor">
                <label class="field">
                  <span>章节标题</span>
                  <input v-model="mod.title" type="text" :disabled="isFrozen">
                </label>
                <label class="field">
                  <span>副标题</span>
                  <input v-model="mod.subtitle" type="text" :disabled="isFrozen">
                </label>
                <label class="field">
                  <span>编者注释</span>
                  <input v-model="mod.note" type="text" :disabled="isFrozen" placeholder="可选：手工编者按">
                </label>
                <label class="field">
                  <span>手写短评（支持 &#123;&#123;member:member_key&#125;&#125; 动态隐私映射）</span>
                  <textarea v-model="mod.ai_copy" rows="2" :disabled="isFrozen" />
                </label>
              </div>
            </div>
          </VueDraggable>
        </div>

        <div class="orch-section">
          <div class="orch-head">
            <h3>引入钉选事件与名场面 ({{ draftPinnedIds.length }}/{{ pins.length }})</h3>
          </div>
          <p v-if="!pins.length" class="muted">
            当前数据集暂无钉选条目，可在「事件、传播与名场面」或「话题与记忆」一键钉选。
          </p>
          <div v-else class="pin-checks">
            <label v-for="p in pins" :key="p.pin_id" class="pin-chk">
              <input
                type="checkbox"
                :disabled="isFrozen"
                :checked="draftPinnedIds.includes(p.pin_id)"
                @change="togglePinId(p.pin_id)"
              >
              <span>
                <strong>{{ p.title }}</strong>
                <small>{{ p.summary }}</small>
              </span>
            </label>
          </div>
        </div>

        <StudioAiPanel
          :plan="activePlan"
          :ensure-saved="ensureDraftSaved"
          @changed="selectPlan($event)"
        />

        <div class="orch-actions">
          <button
            v-if="!isFrozen"
            type="button"
            class="btn-primary"
            :disabled="busy"
            @click="handleSavePlan"
          >
            {{ busy ? "保存中…" : "保存编排并刷新预览" }}
          </button>
          <button
            type="button"
            class="btn-danger"
            :disabled="busy"
            @click="handleDeletePlan"
          >
            删除计划
          </button>
        </div>
      </aside>

      <section class="preview-canvas" aria-label="同源实时预览画布">
        <SceneRenderer
          :bundle="{ ...previewBundle, themeId: previewThemeId }"
          :view-mode="previewViewMode"
          :selected-person-id="previewPersonId"
          @update:view-mode="previewViewMode = $event"
          @update:selected-person-id="previewPersonId = $event"
          @update:theme-id="handleThemeChange"
        />
      </section>
    </div>
  </div>
</template>

<style scoped>
.studio-page {
  display: grid;
  gap: 14px;
}
.studio-topbar {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 12px 14px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.plan-select,
.theme-select {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 13px;
  background: #fff;
}
.state-badge {
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
}
.state-badge--edit {
  background: #dbeafe;
  color: #1e40af;
}
.state-badge--frozen {
  background: #d1fae5;
  color: #065f46;
}
.state-badge--warn {
  background: #fef3c7;
  color: #92400e;
}
.view-switch {
  display: inline-flex;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  overflow: hidden;
}
.view-switch button {
  height: 32px;
  padding: 0 10px;
  border: 0;
  background: #fff;
  font-size: 12px;
  cursor: pointer;
}
.view-switch button.active {
  background: #0f766e;
  color: #fff;
  font-weight: 600;
}

.pins-panel {
  background: #0f172a;
  color: #e2e8f0;
  border-radius: 12px;
  padding: 14px;
}
.pins-panel h4 {
  margin: 0 0 10px;
  font-size: 13px;
}
.pins-dl {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px;
  font-size: 11px;
}
.pins-dl dt {
  color: #94a3b8;
}
.pins-dl dd {
  margin: 2px 0 0;
  word-break: break-all;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.studio-split {
  display: grid;
  grid-template-columns: 360px 1fr;
  gap: 16px;
  align-items: start;
}
@media (max-width: 1120px) {
  .studio-split {
    grid-template-columns: 1fr;
  }
}

.orchestrator {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 14px;
  display: grid;
  gap: 14px;
}
.orch-section {
  display: grid;
  gap: 8px;
}
.orch-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.orch-head h3 {
  margin: 0;
  font-size: 14px;
}
.orch-head small {
  color: #64748b;
  font-size: 11px;
}
.mode-chip {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #334155;
}
.field {
  display: grid;
  gap: 3px;
  font-size: 12px;
  color: #475569;
}
.field input,
.field textarea {
  width: 100%;
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  font-size: 12px;
  font-family: inherit;
}

.copy-warn {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 12px;
  display: grid;
  gap: 4px;
}

.module-list {
  display: grid;
  gap: 6px;
}
.mod-item {
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  padding: 8px;
  background: #f8fafc;
}
.mod-item--omitted {
  opacity: 0.65;
  background: #f1f5f9;
}
.mod-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.drag-handle {
  cursor: grab;
  color: #94a3b8;
  user-select: none;
  font-weight: 700;
}
.mod-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.mod-meta strong {
  font-size: 12px;
}
.mod-meta small {
  font-size: 10px;
  color: #64748b;
}
.omit-tag {
  color: #b45309 !important;
}
.mod-editor {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #cbd5e1;
  display: grid;
  gap: 6px;
}
.mini-btn {
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 6px;
  padding: 2px 7px;
  font-size: 11px;
  cursor: pointer;
}

.pin-checks {
  display: grid;
  gap: 6px;
  max-height: 180px;
  overflow-y: auto;
}
.pin-chk {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12px;
  padding: 6px;
  border-radius: 6px;
  background: #f8fafc;
}
.pin-chk span {
  display: flex;
  flex-direction: column;
}
.pin-chk small {
  font-size: 11px;
  color: #64748b;
}

.orch-actions {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid #e2e8f0;
}
.preview-canvas {
  min-width: 0;
}

.btn-primary {
  height: 34px;
  padding: 0 13px;
  border: 0;
  border-radius: 8px;
  background: #0f766e;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.btn-secondary {
  height: 34px;
  padding: 0 12px;
  border: 1px solid #0f766e;
  border-radius: 8px;
  background: #f0fdfa;
  color: #0f766e;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.btn-freeze {
  height: 34px;
  padding: 0 12px;
  border: 0;
  border-radius: 8px;
  background: #1d4ed8;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.btn-ghost {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  color: #334155;
  font-size: 12px;
  cursor: pointer;
}
.btn-danger {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #fca5a5;
  border-radius: 8px;
  background: #fef2f2;
  color: #991b1b;
  font-size: 12px;
  cursor: pointer;
}
.empty-box {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 28px;
  text-align: center;
}
.banner-ok {
  margin: 0;
  padding: 9px 12px;
  border-radius: 8px;
  background: #ecfdf5;
  color: #065f46;
  font-size: 12px;
}
.banner-err {
  margin: 0;
  padding: 9px 12px;
  border-radius: 8px;
  background: #fef2f2;
  color: #991b1b;
  font-size: 12px;
}
.muted {
  color: #64748b;
  font-size: 12px;
}
</style>
