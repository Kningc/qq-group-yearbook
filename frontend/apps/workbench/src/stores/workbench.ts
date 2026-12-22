import { defineStore } from "pinia";
import { reactive, ref } from "vue";
import {
  api,
  type CompareEvidenceRequest,
  type DatasetDto,
  type GroupDto,
  type ImportRecordDto,
  type InteractionScope,
  type JobDto,
  type MemberDto,
  type MetricEnvelopeDto,
  type PresentedMessageDto,
} from "../shared/api/client";
import { zonedDateEndMs, zonedDateStartMs } from "../shared/time";

export type WorkbenchTab =
  | "imports"
  | "overview"
  | "members"
  | "network"
  | "compare"
  | "topics"
  | "events"
  | "media"
  | "search"
  | "governance"
  | "studio"
  | "ai"
  | "qa";

export const useWorkbenchStore = defineStore("workbench", () => {
  const activeTab = ref<WorkbenchTab>("overview");
  const groups = ref<GroupDto[]>([]);
  const activeGroupId = ref<string | null>(null);
  const imports = ref<ImportRecordDto[]>([]);
  const datasets = ref<DatasetDto[]>([]);
  const activeDatasetId = ref<string | null>(null);
  const jobs = ref<JobDto[]>([]);
  const members = ref<MemberDto[]>([]);
  const memberMap = ref<Record<string, MemberDto>>({});
  const metrics = ref<Record<string, MetricEnvelopeDto>>({});

  const loading = ref(false);
  const error = ref<string | null>(null);

  const filters = reactive<{
    interactionScope: InteractionScope;
    timezone: string;
    startDate: string;
    endDate: string;
    memberKey: string | null;
    elemType: string | null;
  }>({
    interactionScope: "all",
    timezone: "Asia/Shanghai",
    startDate: "",
    endDate: "",
    memberKey: null,
    elemType: null,
  });

  // Context / drilldown drawer state
  const drawerOpen = ref(false);
  const drawerTitle = ref("");
  const drawerSubtitle = ref("");
  const drawerLoading = ref(false);
  const drawerError = ref<string | null>(null);
  const drawerTargetMsgId = ref<string | null>(null);
  const drawerMessages = ref<PresentedMessageDto[]>([]);

  let metricsSeq = 0;
  let drawerSeq = 0;

  function activeFilterParams() {
    return {
      interaction_scope: filters.interactionScope,
      timezone: filters.timezone,
      start_ts_ms: zonedDateStartMs(filters.startDate, filters.timezone),
      end_ts_ms: zonedDateEndMs(filters.endDate, filters.timezone),
      member_keys: filters.memberKey ? [filters.memberKey] : undefined,
      elem_types: filters.elemType ? [filters.elemType] : undefined,
      include_local_assets: true,
    };
  }

  async function bootstrap(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const [gList, jList] = await Promise.all([api.listGroups(), api.listJobs()]);
      groups.value = gList;
      jobs.value = jList;
      if (gList.length > 0) {
        const targetGroup = activeGroupId.value ?? gList[0].group_id;
        await selectGroup(targetGroup);
      } else {
        activeTab.value = "imports";
      }
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      loading.value = false;
    }
  }

  async function selectGroup(groupId: string): Promise<void> {
    const groupChanged = activeGroupId.value !== groupId;
    activeGroupId.value = groupId;
    if (groupChanged) {
      metrics.value = {};
      memberMap.value = {};
      filters.memberKey = null;
    }
    const [impList, dsList, memList] = await Promise.all([
      api.listImports(groupId),
      api.listDatasets(groupId),
      api.listMembers(groupId),
    ]);
    imports.value = impList;
    datasets.value = dsList;
    members.value = memList;
    const map: Record<string, MemberDto> = {};
    for (const m of memList) map[m.member_key] = m;
    memberMap.value = map;

    if (dsList.length > 0) {
      const targetDs =
        activeDatasetId.value && dsList.some((d) => d.dataset_id === activeDatasetId.value)
          ? activeDatasetId.value
          : dsList[0].dataset_id;
      await selectDataset(targetDs);
    } else {
      activeDatasetId.value = null;
      metrics.value = {};
      memberMap.value = {};
    }
  }

  async function selectDataset(datasetId: string): Promise<void> {
    const datasetChanged = activeDatasetId.value !== datasetId;
    activeDatasetId.value = datasetId;
    if (datasetChanged) {
      metrics.value = {};
      memberMap.value = {};
      filters.memberKey = null;
    }
    drawerSeq += 1;
    drawerOpen.value = false;
    drawerLoading.value = false;
    drawerError.value = null;
    drawerMessages.value = [];
    drawerTargetMsgId.value = null;
    await refreshMetrics();
  }

  async function refreshMetrics(): Promise<void> {
    if (!activeDatasetId.value) return;
    const seq = ++metricsSeq;
    const targetDs = activeDatasetId.value;
    const targetGroup = activeGroupId.value;
    loading.value = true;
    error.value = null;
    try {
      const resp = await api.getMetrics(targetDs, "all", activeFilterParams());
      if (seq !== metricsSeq || activeDatasetId.value !== targetDs) return;
      metrics.value = resp.metrics;
      memberMap.value = resp.members;
      if (targetGroup) {
        const memList = await api.listMembers(targetGroup);
        if (seq !== metricsSeq || activeDatasetId.value !== targetDs) return;
        members.value = memList;
      }
    } catch (err) {
      if (seq !== metricsSeq || activeDatasetId.value !== targetDs) return;
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      if (seq === metricsSeq) {
        loading.value = false;
      }
    }
  }

  async function refreshJobs(): Promise<void> {
    jobs.value = await api.listJobs();
  }

  function resetFilters(): void {
    filters.interactionScope = "all";
    filters.timezone = "Asia/Shanghai";
    filters.startDate = "";
    filters.endDate = "";
    filters.memberKey = null;
    filters.elemType = null;
    void refreshMetrics();
  }

  async function openMessageContext(msgId: string, title = "消息上下文"): Promise<void> {
    if (!activeDatasetId.value) return;
    const seq = ++drawerSeq;
    const targetDs = activeDatasetId.value;
    drawerOpen.value = true;
    drawerTitle.value = title;
    drawerSubtitle.value = `目标消息 ID: ${msgId}`;
    drawerLoading.value = true;
    drawerError.value = null;
    drawerTargetMsgId.value = msgId;
    try {
      const ctx = await api.getMessageContext(targetDs, msgId, 10, 10);
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawerMessages.value = ctx.items;
    } catch (err) {
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawerError.value = err instanceof Error ? err.message : String(err);
      drawerMessages.value = [];
    } finally {
      if (seq === drawerSeq) {
        drawerLoading.value = false;
      }
    }
  }

  async function openWindowDrilldown(
    title: string,
    params: { start_ts_ms?: number; end_ts_ms?: number; member_keys?: string[] },
  ): Promise<void> {
    if (!activeDatasetId.value) return;
    const seq = ++drawerSeq;
    const targetDs = activeDatasetId.value;
    drawerOpen.value = true;
    drawerTitle.value = title;
    drawerSubtitle.value = "按时间或成员下钻原文（点击任意消息可展开前后文）";
    drawerLoading.value = true;
    drawerError.value = null;
    drawerTargetMsgId.value = null;
    try {
      const active = activeFilterParams();
      const res = await api.searchMessages(targetDs, {
        start_ts_ms: params.start_ts_ms ?? active.start_ts_ms,
        end_ts_ms: params.end_ts_ms ?? active.end_ts_ms,
        member_keys: params.member_keys ?? active.member_keys,
        elem_types: active.elem_types,
        interaction_scope: active.interaction_scope,
        limit: 60,
        offset: 0,
      });
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawerMessages.value = res.items;
      drawerSubtitle.value = `共命中 ${res.total} 条，展示前 ${res.items.length} 条`;
    } catch (err) {
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawerError.value = err instanceof Error ? err.message : String(err);
      drawerMessages.value = [];
    } finally {
      if (seq === drawerSeq) {
        drawerLoading.value = false;
      }
    }
  }

  /** Open the exact original messages behind one reported comparison number. */
  async function openEvidence(title: string, body: CompareEvidenceRequest): Promise<void> {
    if (activeDatasetId.value !== body.dataset_id) return;
    const seq = ++drawerSeq;
    drawerOpen.value = true;
    drawerTitle.value = title;
    drawerSubtitle.value = "";
    drawerLoading.value = true;
    drawerError.value = null;
    drawerTargetMsgId.value = null;
    try {
      const res = await api.listCompareEvidence({ ...body, limit: 100, offset: 0 });
      if (seq !== drawerSeq || activeDatasetId.value !== body.dataset_id) return;
      drawerMessages.value = res.items;
      drawerSubtitle.value = `共 ${res.total} 条，展示前 ${res.items.length} 条`;
    } catch (err) {
      if (seq !== drawerSeq || activeDatasetId.value !== body.dataset_id) return;
      drawerError.value = err instanceof Error ? err.message : String(err);
      drawerMessages.value = [];
    } finally {
      if (seq === drawerSeq) drawerLoading.value = false;
    }
  }

  function closeDrawer(): void {
    drawerSeq += 1;
    drawerOpen.value = false;
    drawerLoading.value = false;
  }

  return {
    activeTab,
    groups,
    activeGroupId,
    imports,
    datasets,
    activeDatasetId,
    jobs,
    members,
    memberMap,
    metrics,
    loading,
    error,
    filters,
    drawerOpen,
    drawerTitle,
    drawerSubtitle,
    drawerLoading,
    drawerError,
    drawerTargetMsgId,
    drawerMessages,
    activeFilterParams,
    bootstrap,
    selectGroup,
    selectDataset,
    refreshMetrics,
    refreshJobs,
    resetFilters,
    openMessageContext,
    openWindowDrilldown,
    openEvidence,
    closeDrawer,
  };
});
