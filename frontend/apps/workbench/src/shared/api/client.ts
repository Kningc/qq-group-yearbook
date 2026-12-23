import type { components } from "../../generated/api-types";

export type GroupDto = components["schemas"]["GroupDto"];
export type ImportRecordDto = components["schemas"]["ImportRecordDto"];
export type ImportProbeResponse = components["schemas"]["ImportProbeResponse"];
export type SourceBrowseResponse = components["schemas"]["SourceBrowseResponse"];
export type ImportCreateResponse = components["schemas"]["ImportCreateResponse"];
export type DatasetDto = components["schemas"]["DatasetDto"];
export type JobDto = components["schemas"]["JobDto"];
export type MemberDto = components["schemas"]["MemberDto"];
export type PresentedMessageDto = components["schemas"]["PresentedMessageDto"];
export type MetricEnvelopeDto = components["schemas"]["MetricEnvelopeDto"];
export type DatasetMetricsResponse = components["schemas"]["DatasetMetricsResponse"];
export type DatasetSearchResponse = components["schemas"]["DatasetSearchResponse"];
export type MessageContextResponse = components["schemas"]["MessageContextResponse"];
export type BotConfirmResponse = components["schemas"]["BotConfirmResponse"];
export type PreviewSceneBundleDto = components["schemas"]["PreviewSceneBundleDto"];
export type InteractionScope = components["schemas"]["InteractionScope"];
export type AvailabilityStatus = components["schemas"]["AvailabilityStatus"];
export type LexiconRuleType = components["schemas"]["LexiconRuleType"];
export type LexiconRuleDto = components["schemas"]["LexiconRuleDto"];
export type LexiconStateResponse = components["schemas"]["LexiconStateResponse"];
export type LexiconMutationResponse = components["schemas"]["LexiconMutationResponse"];
export type MemoryArchaeologyResponse = components["schemas"]["MemoryArchaeologyResponse"];
export type PinHighlightDto = components["schemas"]["PinHighlightDto"];
export type NetworkViewResponse = components["schemas"]["NetworkViewResponse"];
export type NetworkEvolutionResponse = components["schemas"]["NetworkEvolutionResponse"];
export type PairComparisonResponse = components["schemas"]["PairComparisonResponse"];
export type EventReplayResponse = components["schemas"]["EventReplayResponse"];
export type TimelinesResponse = components["schemas"]["TimelinesResponse"];
export type HighlightCandidatesResponse = components["schemas"]["HighlightCandidatesResponse"];
export type ThumbnailCacheClearResponse = components["schemas"]["ThumbnailCacheClearResponse"];
export type ThemeManifestDto = components["schemas"]["ThemeManifestDto"];
export type RecapModuleDto = components["schemas"]["RecapModuleDto"];
export type RecapBlockConfigDto = components["schemas"]["RecapBlockConfigDto"];
export type RecapPersonalConfigDto = components["schemas"]["RecapPersonalConfigDto"];
export type RecapPlanUpdateRequest = components["schemas"]["RecapPlanUpdateRequest"];
export type BlockCandidateDto = components["schemas"]["BlockCandidateDto"];
export type BlockChoicesDto = components["schemas"]["BlockChoicesDto"];
export type CardChoicesDto = components["schemas"]["CardChoicesDto"];
export type PlanChoicesResponse = components["schemas"]["PlanChoicesResponse"];
export type RecapPrivacyOptionsDto = components["schemas"]["RecapPrivacyOptionsDto"];
export type RecapVersionPinsDto = components["schemas"]["RecapVersionPinsDto"];
export type RecapPlanDto = components["schemas"]["RecapPlanDto"];
export type StudioMemberOptionDto = components["schemas"]["StudioMemberOptionDto"];
export type StudioSceneBundleDto = components["schemas"]["StudioSceneBundleDto"];
export type StudioPreviewResponse = components["schemas"]["StudioPreviewResponse"];
export type PlanNetworkResponse = components["schemas"]["PlanNetworkResponse"];
export type MergePreviewRequest = components["schemas"]["MergePreviewRequest"];
export type DatasetHistoryResponse = components["schemas"]["DatasetHistoryResponse"];
export type DatasetPatchRequest = components["schemas"]["DatasetPatchRequest"];
export type ConflictAuditResponse = components["schemas"]["ConflictAuditResponse"];
export type MessageConflictDto = components["schemas"]["MessageConflictDto"];
export type ExportTimePatchRequest = components["schemas"]["ExportTimePatchRequest"];
export type ExportTimePatchResponse = components["schemas"]["ExportTimePatchResponse"];
export type ObservationHistoryResponse = components["schemas"]["ObservationHistoryResponse"];
export type ObservationTrackDto = components["schemas"]["ObservationTrackDto"];
export type DeleteImpactResponse = components["schemas"]["DeleteImpactResponse"];
export type PeriodOptionsResponse = components["schemas"]["PeriodOptionsResponse"];
export type PeriodSideDto = components["schemas"]["PeriodSideDto"];
export type ComparePeriodsRequest = components["schemas"]["ComparePeriodsRequest"];
export type ComparePeriodsResponse = components["schemas"]["ComparePeriodsResponse"];
export type CompareDatasetsRequest = components["schemas"]["CompareDatasetsRequest"];
export type CompareDatasetsResponse = components["schemas"]["CompareDatasetsResponse"];
export type CompareEvidenceRequest = components["schemas"]["CompareEvidenceRequest"];
export type CompareEvidenceResponse = components["schemas"]["CompareEvidenceResponse"];
export type ComparabilityCheckDto = components["schemas"]["ComparabilityCheckDto"];
export type MetricDeltaDto = components["schemas"]["MetricDeltaDto"];
export type CompositionDeltaDto = components["schemas"]["CompositionDeltaDto"];
export type BucketAttributionDto = components["schemas"]["BucketAttributionDto"];
export type DecompositionDto = components["schemas"]["DecompositionDto"];
export type GroupContributionDto = components["schemas"]["GroupContributionDto"];
export type TermDeltaDto = components["schemas"]["TermDeltaDto"];

export type AiConfigResponse = components["schemas"]["AiConfigResponse"];
export type AiSlotDto = components["schemas"]["AiSlotDto"];
export type AiSlot = components["schemas"]["AiSlot"];
export type AiSlotPatchRequest = components["schemas"]["AiSlotPatchRequest"];
export type AiSettingsPatchRequest = components["schemas"]["AiSettingsPatchRequest"];
export type AiGrantDto = components["schemas"]["AiGrantDto"];
export type AiGrantRequest = components["schemas"]["AiGrantRequest"];
export type AiGenerateRequest = components["schemas"]["AiGenerateRequest"];
export type AiKind = components["schemas"]["AiKind"];
export type AiTone = components["schemas"]["AiTone"];
export type AiJobResponse = components["schemas"]["AiJobResponse"];
export type AiBatchDto = components["schemas"]["AiBatchDto"];
export type AiPrivacyRiskDto = components["schemas"]["AiPrivacyRiskDto"];
export type AiRequestResponse = components["schemas"]["AiRequestResponse"];
export type AiNoteDto = components["schemas"]["AiNoteDto"];
export type AiNotePatchRequest = components["schemas"]["AiNotePatchRequest"];
export type AiUsageDto = components["schemas"]["AiUsageDto"];
export type PlanAiContentDto = components["schemas"]["PlanAiContentDto"];
export type PlanAiSectionDto = components["schemas"]["PlanAiSectionDto"];
export type VlmCandidateDto = components["schemas"]["VlmCandidateDto"];

export interface MetricsQueryParams {
  interaction_scope?: InteractionScope;
  start_ts_ms?: number | null;
  end_ts_ms?: number | null;
  member_keys?: string[];
  elem_types?: string[];
  timezone?: string;
  include_local_assets?: boolean;
}

export interface SearchQueryParams {
  q?: string;
  member_keys?: string[];
  start_ts_ms?: number | null;
  end_ts_ms?: number | null;
  elem_types?: string[];
  has_image?: boolean | null;
  has_reply?: boolean | null;
  has_file?: boolean | null;
  interaction_scope?: InteractionScope;
  limit?: number;
  offset?: number;
}

const FIELD_NAMES: Record<string, string> = {
  max_input_tokens: "单批输入上限",
  max_output_tokens: "输出上限",
  max_budget_tokens: "单个任务的 token 上限",
  timeout_s: "超时",
  concurrency: "同时写几份",
  temperature: "温度",
  input_price: "输入单价",
  output_price: "输出单价",
  base_url: "服务地址",
  model: "模型名称",
  api_key: "密钥",
  title: "标题",
  text: "正文",
};
interface RejectedField {
  type?: string;
  loc?: (string | number)[];
  limits?: Record<string, number>;
}

/** Say which field the API refused and what it allows, instead of a bare status code. */
function rejectedFields(detail: unknown): string | undefined {
  if (!Array.isArray(detail) || !detail.length) return undefined;
  const texts = (detail as RejectedField[]).map(({ type = "", loc = [], limits = {} }) => {
    const field = String(loc.filter((part) => typeof part === "string").at(-1) ?? "");
    const name = FIELD_NAMES[field] ?? field;
    const { le, lt, ge, gt, max_length: longest } = limits;
    if (le !== undefined) return `${name}最多 ${le}`;
    if (ge !== undefined) return `${name}最少 ${ge}`;
    if (lt !== undefined) return `${name}要小于 ${lt}`;
    if (gt !== undefined) return `${name}要大于 ${gt}`;
    if (longest !== undefined) return `${name}太长，最多 ${longest} 项或字`;
    if (type === "missing") return `没有填${name}`;
    if (/^(int|float)_/.test(type)) return `${name}要填数字`;
    return `${name}填得不对`;
  });
  return [...new Set(texts)].join("；");
}

async function readErrorDetail(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as {
      error?: { message?: string };
      message?: string;
      detail?: unknown;
    };
    const plain = typeof body.detail === "string" ? body.detail : rejectedFields(body.detail);
    return body.error?.message || body.message || plain || `HTTP ${resp.status}`;
  } catch {
    return `HTTP ${resp.status}`;
  }
}

function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  return requestJson<T>(url, {
    method,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    throw new Error(await readErrorDetail(resp));
  }
  return (await resp.json()) as T;
}

async function requestBlob(
  url: string,
  init?: RequestInit,
): Promise<{ blob: Blob; filename: string }> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    throw new Error(await readErrorDetail(resp));
  }
  const cd = resp.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(cd);
  const filename = match?.[1] ?? "recap-export";
  return { blob: await resp.blob(), filename };
}

function toQueryString(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) {
      for (const item of v) {
        if (item !== undefined && item !== null && item !== "") {
          sp.append(k, String(item));
        }
      }
    } else {
      sp.set(k, String(v));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  listGroups: () => requestJson<GroupDto[]>("/api/groups"),
  listImports: (groupId: string) =>
    requestJson<ImportRecordDto[]>(`/api/groups/${encodeURIComponent(groupId)}/imports`),
  listDatasets: (groupId: string) =>
    requestJson<DatasetDto[]>(`/api/groups/${encodeURIComponent(groupId)}/datasets`),
  listMembers: (groupId: string) =>
    requestJson<MemberDto[]>(`/api/groups/${encodeURIComponent(groupId)}/members`),
  browseSources: (path?: string) =>
    requestJson<SourceBrowseResponse>(
      `/api/imports/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`,
    ),
  probeImport: (sourcePath: string) =>
    requestJson<ImportProbeResponse>("/api/imports/probe", {
      method: "POST",
      body: JSON.stringify({ source_path: sourcePath }),
    }),
  createImport: (payload: components["schemas"]["ImportCreateRequest"]) =>
    requestJson<ImportCreateResponse>("/api/imports", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteImport: (importId: string, deleteFrozenPlans = false) => {
    const qs = deleteFrozenPlans ? "?delete_frozen_plans=true" : "";
    return requestJson<components["schemas"]["DeleteImportResponse"]>(
      `/api/imports/${encodeURIComponent(importId)}${qs}`,
      { method: "DELETE" },
    );
  },
  createDataset: (payload: components["schemas"]["DatasetCreateRequest"]) =>
    requestJson<DatasetDto>("/api/datasets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  previewMerge: (groupId: string, payload: MergePreviewRequest) =>
    requestJson<DatasetHistoryResponse>(
      `/api/groups/${encodeURIComponent(groupId)}/merge-preview`,
      { method: "POST", body: JSON.stringify(payload) },
    ),
  updateDataset: (datasetId: string, payload: DatasetPatchRequest) =>
    requestJson<DatasetDto>(`/api/datasets/${encodeURIComponent(datasetId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getDatasetHistory: (datasetId: string) =>
    requestJson<DatasetHistoryResponse>(`/api/datasets/${encodeURIComponent(datasetId)}/history`),
  getConflictAudit: (
    datasetId: string,
    params: { category: ConflictAuditResponse["category"]; limit?: number; offset?: number },
  ) =>
    requestJson<ConflictAuditResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/history/conflicts${toQueryString(params)}`,
    ),
  getObservationHistory: (datasetId: string, onlyDifferences: boolean) =>
    requestJson<ObservationHistoryResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/history/observations${toQueryString({
        only_differences: onlyDifferences,
      })}`,
    ),
  patchExportTime: (importId: string, payload: Partial<ExportTimePatchRequest>) =>
    requestJson<ExportTimePatchResponse>(
      `/api/imports/${encodeURIComponent(importId)}/export-time`,
      { method: "PATCH", body: JSON.stringify(payload) },
    ),
  getDeleteImpact: (importId: string) =>
    requestJson<DeleteImpactResponse>(`/api/imports/${encodeURIComponent(importId)}/delete-impact`),
  getPeriodOptions: (datasetId: string, timezone: string) =>
    requestJson<PeriodOptionsResponse>(
      `/api/compare/periods/options${toQueryString({ dataset_id: datasetId, timezone })}`,
    ),
  comparePeriods: (payload: ComparePeriodsRequest) =>
    requestJson<ComparePeriodsResponse>("/api/compare/periods", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listCompareEvidence: (payload: CompareEvidenceRequest) =>
    requestJson<CompareEvidenceResponse>("/api/compare/evidence", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  compareDatasets: (payload: CompareDatasetsRequest) =>
    requestJson<CompareDatasetsResponse>("/api/compare/datasets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listJobs: () => requestJson<JobDto[]>("/api/jobs?limit=50"),
  retryJob: (jobId: string) =>
    requestJson<JobDto>(`/api/jobs/${encodeURIComponent(jobId)}/retry`, { method: "POST" }),
  cancelJob: (jobId: string) =>
    requestJson<JobDto>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" }),
  patchMember: (
    groupId: string,
    memberKey: string,
    body: components["schemas"]["MemberGovernancePatchRequest"],
  ) =>
    requestJson<MemberDto>(
      `/api/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(memberKey)}`,
      { method: "PATCH", body: JSON.stringify(body) },
    ),
  confirmBots: (groupId: string, confirmations: { member_key: string; is_bot_confirmed: boolean }[]) =>
    requestJson<BotConfirmResponse>(`/api/groups/${encodeURIComponent(groupId)}/bots/confirm`, {
      method: "POST",
      body: JSON.stringify({ confirmations }),
    }),
  getMetrics: (datasetId: string, domain: string, params: MetricsQueryParams = {}) => {
    const qs = toQueryString({
      interaction_scope: params.interaction_scope,
      start_ts_ms: params.start_ts_ms,
      end_ts_ms: params.end_ts_ms,
      member_key: params.member_keys,
      elem_type: params.elem_types,
      timezone: params.timezone,
      include_local_assets: params.include_local_assets,
    });
    return requestJson<DatasetMetricsResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/metrics/${encodeURIComponent(domain)}${qs}`,
    );
  },
  getQa: (datasetId: string, timezone?: string) => {
    const qs = toQueryString({ timezone });
    return requestJson<DatasetMetricsResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/qa${qs}`,
    );
  },
  searchMessages: (datasetId: string, params: SearchQueryParams = {}) => {
    const qs = toQueryString({
      q: params.q,
      member_key: params.member_keys,
      start_ts_ms: params.start_ts_ms,
      end_ts_ms: params.end_ts_ms,
      elem_type: params.elem_types,
      has_image: params.has_image,
      has_reply: params.has_reply,
      has_file: params.has_file,
      interaction_scope: params.interaction_scope,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    });
    return requestJson<DatasetSearchResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/search${qs}`,
    );
  },
  getMessageContext: (datasetId: string, msgId: string, before = 10, after = 10) =>
    requestJson<MessageContextResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/messages/${encodeURIComponent(msgId)}/context?before=${before}&after=${after}`,
    ),
  getPreviewBundle: (
    datasetId: string,
    interactionScope: InteractionScope,
    timezone: string,
    themeId: string,
  ) => {
    const qs = toQueryString({
      interaction_scope: interactionScope,
      timezone,
      theme_id: themeId,
    });
    return requestJson<PreviewSceneBundleDto>(
      `/api/datasets/${encodeURIComponent(datasetId)}/preview/bundle${qs}`,
    );
  },
  previewHtmlUrl: (
    datasetId: string,
    interactionScope: InteractionScope,
    timezone: string,
    themeId: string,
  ) => {
    const qs = toQueryString({
      interaction_scope: interactionScope,
      timezone,
      theme_id: themeId,
    });
    return `/api/datasets/${encodeURIComponent(datasetId)}/preview/html${qs}`;
  },
  getLexicon: (groupId: string) =>
    requestJson<LexiconStateResponse>(`/api/groups/${encodeURIComponent(groupId)}/lexicon`),
  addLexiconRule: (
    groupId: string,
    payload: components["schemas"]["LexiconRuleCreateRequest"],
  ) =>
    requestJson<LexiconMutationResponse>(`/api/groups/${encodeURIComponent(groupId)}/lexicon`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteLexiconRule: (groupId: string, ruleId: string) =>
    requestJson<LexiconMutationResponse>(
      `/api/groups/${encodeURIComponent(groupId)}/lexicon/${encodeURIComponent(ruleId)}`,
      { method: "DELETE" },
    ),
  undoLexicon: (groupId: string) =>
    requestJson<LexiconMutationResponse>(
      `/api/groups/${encodeURIComponent(groupId)}/lexicon/undo`,
      { method: "POST" },
    ),
  searchMemory: (
    datasetId: string,
    params: {
      q: string;
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    },
  ) => {
    const qs = toQueryString(params);
    return requestJson<MemoryArchaeologyResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/memory${qs}`,
    );
  },
  listPins: (datasetId: string) =>
    requestJson<PinHighlightDto[]>(`/api/datasets/${encodeURIComponent(datasetId)}/pins`),
  createPin: (datasetId: string, payload: components["schemas"]["PinHighlightCreateRequest"]) =>
    requestJson<PinHighlightDto>(`/api/datasets/${encodeURIComponent(datasetId)}/pins`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deletePin: (datasetId: string, pinId: string) =>
    requestJson<{ deleted: boolean }>(
      `/api/datasets/${encodeURIComponent(datasetId)}/pins/${encodeURIComponent(pinId)}`,
      { method: "DELETE" },
    ),
  getNetwork: (
    datasetId: string,
    params: {
      interaction_scope?: InteractionScope;
      layer?: string;
      min_weight?: number;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<NetworkViewResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/network${qs}`,
    );
  },
  getNetworkEvolution: (
    datasetId: string,
    params: {
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<NetworkEvolutionResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/network/evolution${qs}`,
    );
  },
  getPairComparison: (
    datasetId: string,
    memberA: string,
    memberB: string,
    params: {
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
      limit?: number;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<PairComparisonResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/pairs/${encodeURIComponent(memberA)}/${encodeURIComponent(memberB)}${qs}`,
    );
  },
  getEvents: (
    datasetId: string,
    params: {
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<EventReplayResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/events${qs}`,
    );
  },
  applyEventOverride: (
    datasetId: string,
    payload: components["schemas"]["EventOverrideRequest"],
    params: {
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<EventReplayResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/events/overrides${qs}`,
      { method: "POST", body: JSON.stringify(payload) },
    );
  },
  getTimelines: (
    datasetId: string,
    params: {
      kind?: string;
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<TimelinesResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/timelines${qs}`,
    );
  },
  getHighlightCandidates: (
    datasetId: string,
    params: {
      interaction_scope?: InteractionScope;
      start_ts_ms?: number | null;
      end_ts_ms?: number | null;
      timezone?: string;
    } = {},
  ) => {
    const qs = toQueryString(params);
    return requestJson<HighlightCandidatesResponse>(
      `/api/datasets/${encodeURIComponent(datasetId)}/highlights/candidates${qs}`,
    );
  },
  assetThumbnailUrl: (groupId: string, md5: string, maxPx = 320) =>
    `/api/groups/${encodeURIComponent(groupId)}/assets/${encodeURIComponent(md5)}?max_px=${maxPx}`,
  clearThumbnailCache: () =>
    requestJson<ThumbnailCacheClearResponse>("/api/cache/thumbnails", { method: "DELETE" }),
  listThemes: () => requestJson<ThemeManifestDto[]>("/api/themes"),
  listGroupPlans: (groupId: string) =>
    requestJson<RecapPlanDto[]>(`/api/groups/${encodeURIComponent(groupId)}/plans`),
  listDatasetPlans: (datasetId: string) =>
    requestJson<RecapPlanDto[]>(`/api/datasets/${encodeURIComponent(datasetId)}/plans`),
  createPlan: (
    datasetId: string,
    payload: components["schemas"]["RecapPlanCreateRequest"] = {},
  ) =>
    requestJson<RecapPlanDto>(`/api/datasets/${encodeURIComponent(datasetId)}/plans`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePlan: (
    datasetId: string,
    planId: string,
    payload: components["schemas"]["RecapPlanUpdateRequest"],
  ) =>
    requestJson<RecapPlanDto>(
      `/api/datasets/${encodeURIComponent(datasetId)}/plans/${encodeURIComponent(planId)}`,
      { method: "PUT", body: JSON.stringify(payload) },
    ),
  deletePlan: (datasetId: string, planId: string) =>
    requestJson<{ deleted: boolean }>(
      `/api/datasets/${encodeURIComponent(datasetId)}/plans/${encodeURIComponent(planId)}`,
      { method: "DELETE" },
    ),
  deletePlanById: (planId: string) =>
    requestJson<{ deleted: boolean }>(`/api/plans/${encodeURIComponent(planId)}`, {
      method: "DELETE",
    }),
  syncPlan: (datasetId: string, planId: string) =>
    requestJson<RecapPlanDto>(
      `/api/datasets/${encodeURIComponent(datasetId)}/plans/${encodeURIComponent(planId)}/sync`,
      { method: "POST" },
    ),
  freezePlan: (datasetId: string, planId: string) =>
    requestJson<RecapPlanDto>(
      `/api/datasets/${encodeURIComponent(datasetId)}/plans/${encodeURIComponent(planId)}/freeze`,
      { method: "POST" },
    ),
  getPlanPreview: (planId: string, themeId?: string | null) => {
    const qs = toQueryString({ theme_id: themeId });
    return requestJson<StudioPreviewResponse>(
      `/api/plans/${encodeURIComponent(planId)}/preview${qs}`,
    );
  },
  /** Preview edits that are not saved yet. */
  previewPlanChanges: (planId: string, changes: RecapPlanUpdateRequest) =>
    requestJson<StudioPreviewResponse>(`/api/plans/${encodeURIComponent(planId)}/preview`, {
      method: "POST",
      body: JSON.stringify(changes),
    }),
  getPlanChoices: (planId: string, memberKey: string | null = null) =>
    requestJson<PlanChoicesResponse>(
      `/api/plans/${encodeURIComponent(planId)}/choices${toQueryString({ member_key: memberKey })}`,
    ),
  getPlanNetwork: (planId: string, layer = "merged") => {
    const qs = toQueryString({ layer });
    return requestJson<PlanNetworkResponse>(
      `/api/plans/${encodeURIComponent(planId)}/network${qs}`,
    );
  },
  exportPlanHtml: (planId: string, themeId?: string | null) =>
    requestBlob(`/api/plans/${encodeURIComponent(planId)}/export/html`, {
      method: "POST",
      body: JSON.stringify({ theme_id: themeId ?? null }),
    }),
  exportPlanZip: (planId: string, themeId?: string | null) =>
    requestBlob(`/api/plans/${encodeURIComponent(planId)}/export/zip`, {
      method: "POST",
      body: JSON.stringify({ theme_id: themeId ?? null }),
    }),
  exportPlanPoster: (
    planId: string,
    payload: components["schemas"]["PlanExportPosterRequest"],
  ) =>
    requestBlob(`/api/plans/${encodeURIComponent(planId)}/export/poster`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteGroup: (groupId: string, deleteFrozenPlans: boolean) =>
    send<components["schemas"]["GroupDeleteResponse"]>(
      "DELETE",
      `/api/groups/${encodeURIComponent(groupId)}?delete_frozen_plans=${deleteFrozenPlans}`,
    ),
  getAiConfig: () => send<AiConfigResponse>("GET", "/api/ai/config"),
  patchAiConfig: (body: AiSettingsPatchRequest) =>
    send<AiConfigResponse>("PATCH", "/api/ai/config", body),
  patchAiSlot: (slot: AiSlot, body: AiSlotPatchRequest) =>
    send<AiSlotDto>("PATCH", `/api/ai/config/slots/${slot}`, body),
  getAiGrant: (groupId: string) =>
    send<AiGrantDto>("GET", `/api/groups/${encodeURIComponent(groupId)}/ai/grant`),
  giveAiGrant: (groupId: string, body: AiGrantRequest) =>
    send<AiGrantDto>("PUT", `/api/groups/${encodeURIComponent(groupId)}/ai/grant`, body),
  withdrawAiGrant: (groupId: string) =>
    send<AiGrantDto>("DELETE", `/api/groups/${encodeURIComponent(groupId)}/ai/grant`),
  /** Sends at once when the grant covers it, and nothing at all otherwise. */
  generateAi: (datasetId: string, body: AiGenerateRequest) =>
    send<AiJobResponse>("POST", `/api/datasets/${encodeURIComponent(datasetId)}/ai/generate`, body),
  listOpenAiJobs: (groupId: string) =>
    send<AiJobResponse[]>("GET", `/api/groups/${encodeURIComponent(groupId)}/ai/jobs`),
  listAiUsage: (groupId: string) =>
    send<AiUsageDto[]>("GET", `/api/groups/${encodeURIComponent(groupId)}/ai/usage`),
  getAiJob: (jobId: string) =>
    send<AiJobResponse>("GET", `/api/ai/jobs/${encodeURIComponent(jobId)}`),
  getAiRequest: (jobId: string, batchId: string) =>
    send<AiRequestResponse>(
      "GET",
      `/api/ai/jobs/${encodeURIComponent(jobId)}/requests/${encodeURIComponent(batchId)}`,
    ),
  resumeAiJob: (jobId: string, accepted: { batch_id: string; preview_hash: string }[] = []) =>
    send<AiJobResponse>("POST", `/api/ai/jobs/${encodeURIComponent(jobId)}/resume`, { accepted }),
  listAiNotes: (datasetId: string) =>
    send<AiNoteDto[]>("GET", `/api/datasets/${encodeURIComponent(datasetId)}/ai/notes`),
  changeAiNote: (datasetId: string, body: AiNotePatchRequest) =>
    send<AiNoteDto>("PATCH", `/api/datasets/${encodeURIComponent(datasetId)}/ai/notes`, body),
  clearAiNotes: (groupId: string) =>
    send<components["schemas"]["AiClearResponse"]>(
      "DELETE",
      `/api/groups/${encodeURIComponent(groupId)}/ai/notes`,
    ),
  listAiImages: (datasetId: string) =>
    send<VlmCandidateDto[]>("GET", `/api/datasets/${encodeURIComponent(datasetId)}/ai/images`),
};
