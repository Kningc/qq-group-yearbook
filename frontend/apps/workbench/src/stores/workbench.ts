import { defineStore } from "pinia";
import { reactive, ref, shallowRef } from "vue";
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
import { queryClient } from "../shared/api/queryClient";
import { errorText } from "../shared/labels";
import { zonedDateEndMs, zonedDateStartMs } from "../shared/time";

const PAGE_SIZE = 50;
const FAR_FUTURE_MS = Date.UTC(2100, 0, 1);

export interface Filters {
  interactionScope: InteractionScope;
  timezone: string;
  startDate: string;
  endDate: string;
  memberKey: string | null;
  elemType: string | null;
}
export const noFilters = (): Filters => ({
  interactionScope: "all",
  timezone: "Asia/Shanghai",
  startDate: "",
  endDate: "",
  memberKey: null,
  elemType: null,
});

interface MessagePage {
  total: number;
  items: PresentedMessageDto[];
}
interface DrawerState {
  open: boolean;
  title: string;
  loading: boolean;
  loadingMore: boolean;
  error: string | null;
  /** The message everything else surrounds; null while the drawer shows a list. */
  targetId: string | null;
  messages: PresentedMessageDto[];
  total: number;
  highlight: string[];
}
const emptyDrawer = (): DrawerState => ({
  open: false,
  title: "",
  loading: false,
  loadingMore: false,
  error: null,
  targetId: null,
  messages: [],
  total: 0,
  highlight: [],
});

export const useWorkbenchStore = defineStore("workbench", () => {
  /** True once the first load has finished, so an empty workbench differs from a loading one. */
  const ready = ref(false);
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

  /** The filters every number on screen was counted with. The filter bar edits a copy. */
  const filters = reactive<Filters>(noFilters());

  /** The panel that shows original messages. */
  const drawer = reactive<DrawerState>(emptyDrawer());
  const listBehind = shallowRef<DrawerState | null>(null);
  let readMore: ((offset: number) => Promise<MessagePage>) | null = null;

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
      }
    } catch (err) {
      error.value = errorText(err);
    } finally {
      loading.value = false;
      ready.value = true;
    }
  }

  async function selectGroup(groupId: string): Promise<void> {
    const groupChanged = activeGroupId.value !== groupId;
    activeGroupId.value = groupId;
    // Called after every import or dataset change too, so nothing read before is trusted.
    void queryClient.invalidateQueries();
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
    closeDrawer();
    drawer.messages = [];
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
      const params = activeFilterParams();
      const resp = await queryClient.fetchQuery({
        queryKey: ["metrics:all", targetDs, params],
        queryFn: () => api.getMetrics(targetDs, "all", params),
      });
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
      error.value = errorText(err);
    } finally {
      if (seq === metricsSeq) {
        loading.value = false;
      }
    }
  }

  /** Read everything again after a change to names, bots, or the lexicon. */
  async function reload(): Promise<void> {
    void queryClient.invalidateQueries();
    await refreshMetrics();
  }

  async function refreshJobs(): Promise<void> {
    jobs.value = await api.listJobs();
  }

  /** Count again with other filters. Old numbers go at once, so none is read as a new one. */
  async function applyFilters(next: Filters): Promise<void> {
    Object.assign(filters, next);
    metrics.value = {};
    await refreshMetrics();
  }

  /** Show a list of messages. It replaces whatever the drawer held, including the way back. */
  async function openList(
    title: string,
    fetchPage: (datasetId: string, offset: number) => Promise<MessagePage>,
    highlight: string[] = [],
  ): Promise<void> {
    const targetDs = activeDatasetId.value;
    if (!targetDs) return;
    const seq = ++drawerSeq;
    listBehind.value = null;
    Object.assign(drawer, emptyDrawer(), { title, highlight, open: true, loading: true });
    try {
      const page = await fetchPage(targetDs, 0);
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawer.messages = page.items;
      drawer.total = page.total;
      readMore = (offset) => fetchPage(targetDs, offset);
    } catch (err) {
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawer.error = errorText(err);
    } finally {
      if (seq === drawerSeq) drawer.loading = false;
    }
  }

  async function loadMoreMessages(): Promise<void> {
    if (!readMore || drawer.loadingMore) return;
    const seq = drawerSeq;
    drawer.loadingMore = true;
    try {
      const page = await readMore(drawer.messages.length);
      if (seq === drawerSeq) drawer.messages = [...drawer.messages, ...page.items];
    } catch (err) {
      if (seq === drawerSeq) drawer.error = errorText(err);
    } finally {
      if (seq === drawerSeq) drawer.loadingMore = false;
    }
  }

  /** Messages around one message. Opened from a list, that list stays one step behind. */
  async function openMessageContext(msgId: string, title = "前后文"): Promise<void> {
    const targetDs = activeDatasetId.value;
    if (!targetDs) return;
    const seq = ++drawerSeq;
    if (!drawer.open) listBehind.value = null;
    else if (drawer.targetId === null && drawer.messages.length) {
      listBehind.value = { ...drawer, loading: false, loadingMore: false };
    }
    Object.assign(drawer, emptyDrawer(), { title, targetId: msgId, open: true, loading: true });
    try {
      const ctx = await api.getMessageContext(targetDs, msgId, 10, 10);
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawer.messages = ctx.items;
    } catch (err) {
      if (seq !== drawerSeq || activeDatasetId.value !== targetDs) return;
      drawer.error = errorText(err);
    } finally {
      if (seq === drawerSeq) drawer.loading = false;
    }
  }

  function backToList(): void {
    if (!listBehind.value) return;
    drawerSeq += 1;
    Object.assign(drawer, listBehind.value);
    listBehind.value = null;
  }

  async function openWindowDrilldown(
    title: string,
    params: {
      start_ts_ms?: number;
      end_ts_ms?: number;
      member_keys?: string[];
      /** Messages containing these words, written the way the search page takes them. */
      q?: string;
      /** Show everyone and every type, for pages that ignore those two filters. */
      everything?: boolean;
    },
  ): Promise<void> {
    const active = activeFilterParams();
    await openList(
      title,
      (datasetId, offset) =>
        api.searchMessages(datasetId, {
          q: params.q,
          start_ts_ms: params.start_ts_ms ?? active.start_ts_ms,
          end_ts_ms: params.end_ts_ms ?? active.end_ts_ms,
          member_keys: params.member_keys ?? (params.everything ? undefined : active.member_keys),
          elem_types: params.everything ? undefined : active.elem_types,
          interaction_scope: active.interaction_scope,
          limit: PAGE_SIZE,
          offset,
        }),
      params.q ? [params.q] : [],
    );
  }

  /** Open the exact original messages behind one reported comparison number. */
  async function openEvidence(title: string, body: CompareEvidenceRequest): Promise<void> {
    if (activeDatasetId.value !== body.dataset_id) return;
    await openList(
      title,
      (_datasetId, offset) => api.listCompareEvidence({ ...body, limit: PAGE_SIZE, offset }),
      body.term ? [body.term] : [],
    );
  }

  /**
   * Open every message that a statistic counted under the current filters: those using a term, or
   * sent in one hour or on one weekday. The message type filter is the one thing it cannot apply.
   */
  async function openCounted(
    title: string,
    selector: Pick<CompareEvidenceRequest, "term" | "hour" | "weekday">,
    range: { start_ts_ms: number; end_ts_ms: number } | null = null,
  ): Promise<void> {
    if (!activeDatasetId.value) return;
    const active = activeFilterParams();
    await openEvidence(title, {
      dataset_id: activeDatasetId.value,
      // The server limits an open range to the dataset itself.
      start_ts_ms: Math.max(range?.start_ts_ms ?? 0, active.start_ts_ms ?? 0),
      end_ts_ms: Math.min(range?.end_ts_ms ?? FAR_FUTURE_MS, active.end_ts_ms ?? FAR_FUTURE_MS),
      interaction_scope: active.interaction_scope as CompareEvidenceRequest["interaction_scope"],
      timezone: active.timezone,
      member_key: filters.memberKey ?? undefined,
      ...selector,
    });
  }

  /** Open a few known messages as a list. */
  async function openMessages(title: string, ids: string[], highlight: string[] = []): Promise<void> {
    await openList(
      title,
      async (datasetId) => {
        const found = await Promise.all(ids.map((id) => api.getMessageContext(datasetId, id, 0, 0)));
        const items = found.flatMap((c) => c.items);
        return { total: items.length, items };
      },
      highlight,
    );
  }

  function closeDrawer(): void {
    drawerSeq += 1;
    listBehind.value = null;
    drawer.open = false;
    drawer.loading = false;
  }

  return {
    ready,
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
    activeFilterParams,
    bootstrap,
    selectGroup,
    selectDataset,
    refreshMetrics,
    reload,
    refreshJobs,
    applyFilters,
    drawer,
    listBehind,
    openMessageContext,
    openWindowDrilldown,
    openEvidence,
    openCounted,
    openMessages,
    loadMoreMessages,
    backToList,
    closeDrawer,
  };
});
