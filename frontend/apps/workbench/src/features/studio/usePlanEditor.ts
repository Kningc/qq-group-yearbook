import type { SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { ElMessage } from "element-plus";
import { computed, onScopeDispose, ref, watch } from "vue";
import {
  api,
  type InteractionScope,
  type PlanAiContentDto,
  type PinHighlightDto,
  type RecapModuleDto,
  type RecapPersonalConfigDto,
  type RecapPlanDto,
  type RecapPlanUpdateRequest,
  type RecapPrivacyOptionsDto,
  type StudioMemberOptionDto,
  type ThemeManifestDto,
} from "../../shared/api/client";
import { useAiNotes } from "../../shared/ai/useAiNotes";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

/** Outcome of auto-saving a draft before it is frozen or exported. */
export type DraftSaveResult =
  | "saved"
  /** Nothing was stored; the reason is already shown next to the editor. */
  | "failed"
  /** Stored, but the server rebuilt the statistics, so the user should look before continuing. */
  | "needs-review";

const REBUILT_NOTICE =
  "数据集的导入或时间范围在草稿创建后改过。为了让收藏的片段和统计来自同一范围，草稿已按当前数据集重新统计。";

/** Long enough to finish a word, short enough to feel immediate. */
const PREVIEW_DELAY_MS = 350;

const copy = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;
const aiOf = (plan: RecapPlanDto): PlanAiContentDto => ({
  sections: plan.ai_content?.sections ?? [],
  show_page_words: plan.ai_content?.show_page_words ?? true,
  show_interpretation: plan.ai_content?.show_interpretation ?? true,
  show_awards: plan.ai_content?.show_awards ?? true,
  show_theatre: plan.ai_content?.show_theatre ?? true,
});
const personalOf = (plan: RecapPlanDto): RecapPersonalConfigDto => plan.personal ?? { cards: {}, picks: {} };

/** Plans of the current group, the draft being edited, and its preview. */
export function usePlanEditor() {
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
  const draftPersonal = ref<RecapPersonalConfigDto>({ cards: {}, picks: {} });
  const draftAi = ref<PlanAiContentDto>({ sections: [] });
  const draftShowContents = ref(true);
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
  const loading = ref(false);
  const busy = ref(false);
  /** The preview is catching up with unsaved edits. */
  const refreshing = ref(false);
  const statusNotice = ref<string | null>(null);
  const localError = ref<string | null>(null);

  let loadSeq = 0;
  let previewSeq = 0;
  /** The edits the preview shows, as JSON. */
  let previewed = "";
  let previewTimer: ReturnType<typeof setTimeout> | undefined;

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
    if (draftShowContents.value !== (plan.show_contents ?? true)) return true;
    if (JSON.stringify(draftPersonal.value) !== JSON.stringify(personalOf(plan))) return true;
    if (JSON.stringify(draftAi.value) !== JSON.stringify(aiOf(plan))) return true;
    return false;
  });

  /** Everything a save sends. Copied, so later edits cannot change what is being compared. */
  function draftChanges(): RecapPlanUpdateRequest {
    return JSON.parse(
      JSON.stringify({
        title: draftTitle.value,
        subtitle: draftSubtitle.value,
        epilogue: draftEpilogue.value,
        modules: draftModules.value,
        personal: draftPersonal.value,
        show_contents: draftShowContents.value,
        pinned_ids: draftPinnedIds.value,
        privacy_options: draftPrivacy.value,
        ai_content: draftAi.value,
      }),
    ) as RecapPlanUpdateRequest;
  }

  function hydrateDraft(plan: RecapPlanDto): void {
    draftTitle.value = plan.title;
    draftSubtitle.value = plan.subtitle;
    draftEpilogue.value = plan.epilogue;
    draftModules.value = copy(plan.modules);
    draftPersonal.value = copy(personalOf(plan));
    draftAi.value = copy(aiOf(plan));
    draftShowContents.value = plan.show_contents ?? true;
    draftPinnedIds.value = [...plan.pinned_ids];
    draftPrivacy.value = { ...plan.privacy_options };
    previewThemeId.value = plan.theme_id;
    previewed = JSON.stringify(draftChanges());
  }

  function showMembers(opts: StudioMemberOptionDto[]): void {
    memberOptions.value = opts;
    if (!opts.length) {
      previewPersonId.value = null;
      previewViewMode.value = "group";
    } else if (!opts.some((m) => m.person_id === previewPersonId.value)) {
      previewPersonId.value = opts[0].person_id;
    }
  }

  /** Show unsaved edits in the preview. The theme needs no request: the page restyles itself. */
  async function refreshPreview(): Promise<void> {
    const plan = activePlan.value;
    if (!plan || plan.status === "frozen" || busy.value) return;
    const changes = draftChanges();
    const key = JSON.stringify(changes);
    if (key === previewed) return;
    const current = ++previewSeq;
    refreshing.value = true;
    try {
      const res = await api.previewPlanChanges(plan.plan_id, changes);
      if (current !== previewSeq) return;
      previewed = key;
      previewBundle.value = res.bundle as unknown as SceneBundle;
      showMembers(res.member_options ?? []);
      localError.value = null;
    } catch (err) {
      if (current === previewSeq) localError.value = errorText(err);
    } finally {
      if (current === previewSeq) refreshing.value = false;
    }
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
      localError.value = errorText(err);
    } finally {
      if (seq === loadSeq) loading.value = false;
    }
  }

  async function selectPlan(planId: string, overrideTheme?: string | null): Promise<void> {
    const current = ++previewSeq;
    selectedPlanId.value = planId;
    busy.value = true;
    refreshing.value = false;
    localError.value = null;
    try {
      const res = await api.getPlanPreview(planId, overrideTheme ?? null);
      if (current !== previewSeq) return;
      activePlan.value = res.plan;
      previewBundle.value = res.bundle as unknown as SceneBundle;
      hydrateDraft(res.plan);
      if (overrideTheme) previewThemeId.value = overrideTheme;
      showMembers(res.member_options ?? []);
    } catch (err) {
      if (current === previewSeq) localError.value = errorText(err);
    } finally {
      if (current === previewSeq) busy.value = false;
    }
  }

  async function create(themeId: string, scope: InteractionScope): Promise<void> {
    const dsId = store.activeDatasetId;
    if (!dsId) return;
    busy.value = true;
    localError.value = null;
    statusNotice.value = null;
    try {
      const created = await api.createPlan(dsId, {
        theme_id: themeId,
        timezone: store.filters.timezone,
        privacy_options: {
          ...draftPrivacy.value,
          interaction_scope: scope,
        },
      });
      plans.value = [created, ...plans.value];
      ElMessage.success(`已新建“${created.title}”`);
      await selectPlan(created.plan_id);
    } catch (err) {
      localError.value = errorText(err);
    } finally {
      busy.value = false;
    }
  }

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
        ...draftChanges(),
        theme_id: previewThemeId.value,
      });
      plans.value = plans.value.map((p) => (p.plan_id === updated.plan_id ? updated : p));
      const rebuilt = wasRebuilt(plan, updated);
      if (rebuilt) {
        statusNotice.value = `${REBUILT_NOTICE}${quiet ? "请核对预览后再继续。" : ""}`;
      } else if (!quiet) {
        ElMessage.success("已保存，预览已更新");
      }
      await selectPlan(updated.plan_id);
      return rebuilt ? "needs-review" : "saved";
    } catch (err) {
      localError.value = errorText(err);
      return "failed";
    } finally {
      busy.value = false;
    }
  }

  async function ensureDraftSaved(): Promise<DraftSaveResult> {
    if (!hasUnsavedChanges.value) return "saved";
    return saveDraftChanges(true);
  }

  async function sync(): Promise<void> {
    if ((await ensureDraftSaved()) === "failed") return;
    const plan = activePlan.value;
    if (!plan || plan.status === "frozen" || !plan.dataset_id) return;
    busy.value = true;
    localError.value = null;
    statusNotice.value = null;
    try {
      const synced = await api.syncPlan(plan.dataset_id, plan.plan_id);
      plans.value = plans.value.map((p) => (p.plan_id === synced.plan_id ? synced : p));
      ElMessage.success("已换成最新的统计");
      await selectPlan(synced.plan_id);
    } catch (err) {
      localError.value = errorText(err);
    } finally {
      busy.value = false;
    }
  }

  async function freeze(): Promise<void> {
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
      ElMessage.success("报告已冻结，统计不会再变");
      await selectPlan(frozen.plan_id);
    } catch (err) {
      localError.value = errorText(err);
    } finally {
      busy.value = false;
    }
  }

  async function remove(): Promise<void> {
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
      localError.value = errorText(err);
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

  function setTheme(themeId: string): void {
    previewThemeId.value = themeId;
    if (previewBundle.value) {
      previewBundle.value = { ...previewBundle.value, themeId };
    }
  }

  watch(
    [draftTitle, draftSubtitle, draftEpilogue, draftModules, draftPersonal, draftAi, draftShowContents, draftPinnedIds, draftPrivacy, busy],
    () => {
      clearTimeout(previewTimer);
      previewTimer = setTimeout(() => void refreshPreview(), PREVIEW_DELAY_MS);
    },
    { deep: true },
  );
  onScopeDispose(() => clearTimeout(previewTimer));

  /** Words written or changed meanwhile belong in the preview without any edit of the draft. */
  const words = useAiNotes("moment").everything;
  watch(
    () => words.value && JSON.stringify(words.value.filter((n) => n.kind !== "report" && n.kind !== "page")),
    (now, before) => {
      if (!before || now === before) return;
      previewed = "";
      void refreshPreview();
    },
  );

  watch(
    () => [store.activeGroupId, store.activeDatasetId],
    () => {
      void loadStudioList();
    },
    { immediate: true },
  );

  return {
    themes,
    plans,
    pins,
    selectedPlanId,
    activePlan,
    previewBundle,
    memberOptions,
    previewThemeId,
    previewViewMode,
    previewPersonId,
    draftTitle,
    draftSubtitle,
    draftEpilogue,
    draftModules,
    draftPersonal,
    draftAi,
    draftShowContents,
    draftPinnedIds,
    draftPrivacy,
    loading,
    busy,
    refreshing,
    statusNotice,
    localError,
    isFrozen,
    hasUnsavedChanges,
    selectPlan,
    create,
    save: () => saveDraftChanges(false),
    ensureDraftSaved,
    sync,
    freeze,
    remove,
    togglePinId,
    setTheme,
  };
}
