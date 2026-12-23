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
export type AiPreviewRequest = components["schemas"]["AiPreviewRequest"];
export type AiJobResponse = components["schemas"]["AiJobResponse"];
export type AiBatchDto = components["schemas"]["AiBatchDto"];
export type AiBatchDetailResponse = components["schemas"]["AiBatchDetailResponse"];
export type AiRunRequest = components["schemas"]["AiRunRequest"];
export type AiArtifactDto = components["schemas"]["AiArtifactDto"];
export type AiArtifactDetailResponse = components["schemas"]["AiArtifactDetailResponse"];
export type AiSectionDto = components["schemas"]["AiSectionDto"];
export type AiSectionEditDto = components["schemas"]["AiSectionEditDto"];
export type PlanAiAttachResponse = components["schemas"]["PlanAiAttachResponse"];
export type PlanAiPatchRequest = components["schemas"]["PlanAiPatchRequest"];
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

async function readErrorDetail(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as {
      error?: { message?: string };
      message?: string;
      detail?: unknown;
    };
    const plain = typeof body.detail === "string" ? body.detail : undefined;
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
  previewAi: (datasetId: string, body: AiPreviewRequest) =>
    send<AiJobResponse>("POST", `/api/datasets/${encodeURIComponent(datasetId)}/ai/preview`, body),
  runAi: (datasetId: string, body: AiRunRequest) =>
    send<AiJobResponse>("POST", `/api/datasets/${encodeURIComponent(datasetId)}/ai/run`, body),
  listAiJobs: (datasetId: string) =>
    send<AiJobResponse[]>("GET", `/api/datasets/${encodeURIComponent(datasetId)}/ai/jobs`),
  getAiJob: (jobId: string) =>
    send<AiJobResponse>("GET", `/api/ai/jobs/${encodeURIComponent(jobId)}`),
  getAiBatch: (jobId: string, batchId: string) =>
    send<AiBatchDetailResponse>(
      "GET",
      `/api/ai/jobs/${encodeURIComponent(jobId)}/batches/${encodeURIComponent(batchId)}`,
    ),
  retryAiJob: (jobId: string, batchIds?: string[]) =>
    send<AiJobResponse>("POST", `/api/ai/jobs/${encodeURIComponent(jobId)}/retry`, {
      batch_ids: batchIds ?? null,
    }),
  continueAiJob: (jobId: string) =>
    send<AiJobResponse>("POST", `/api/ai/jobs/${encodeURIComponent(jobId)}/continue`),
  listAiArtifacts: (datasetId: string) =>
    send<AiArtifactDto[]>("GET", `/api/datasets/${encodeURIComponent(datasetId)}/ai/artifacts`),
  getAiArtifact: (artifactId: string) =>
    send<AiArtifactDetailResponse>("GET", `/api/ai/artifacts/${encodeURIComponent(artifactId)}`),
  verifyAiArtifact: (artifactId: string, sections: AiSectionEditDto[]) =>
    send<AiArtifactDetailResponse>(
      "POST",
      `/api/ai/artifacts/${encodeURIComponent(artifactId)}/verify`,
      { sections },
    ),
  reviewAiSection: (
    artifactId: string,
    sectionId: string,
    decision: components["schemas"]["ReviewDecision"],
  ) =>
    send<AiArtifactDetailResponse>(
      "POST",
      `/api/ai/artifacts/${encodeURIComponent(artifactId)}/review`,
      { section_id: sectionId, decision },
    ),
  regenerateAiSection: (artifactId: string, sectionId: string) =>
    send<AiJobResponse>(
      "POST",
      `/api/ai/artifacts/${encodeURIComponent(artifactId)}/regenerate`,
      { section_id: sectionId },
    ),
  deleteAiArtifact: (artifactId: string) =>
    send<components["schemas"]["AiDeleteResponse"]>(
      "DELETE",
      `/api/ai/artifacts/${encodeURIComponent(artifactId)}`,
    ),
  attachPlanAi: (planId: string, artifactId: string, sectionIds?: string[]) =>
    send<PlanAiAttachResponse>("POST", `/api/plans/${encodeURIComponent(planId)}/ai`, {
      artifact_id: artifactId,
      section_ids: sectionIds ?? null,
    }),
  patchPlanAi: (planId: string, body: PlanAiPatchRequest) =>
    send<RecapPlanDto>("PATCH", `/api/plans/${encodeURIComponent(planId)}/ai`, body),
  listVlmCandidates: (groupId: string, datasetId: string) =>
    send<VlmCandidateDto[]>(
      "GET",
      `/api/groups/${encodeURIComponent(groupId)}/vlm/candidates${toQueryString({ dataset_id: datasetId })}`,
    ),
  previewVlm: (groupId: string, datasetId: string, md5s: string[]) =>
    send<AiJobResponse>("POST", `/api/groups/${encodeURIComponent(groupId)}/vlm/preview`, {
      dataset_id: datasetId,
      md5s,
    }),
  runVlm: (groupId: string, body: AiRunRequest) =>
    send<AiJobResponse>("POST", `/api/groups/${encodeURIComponent(groupId)}/vlm/run`, body),
  clearVlmCache: (groupId: string) =>
    send<components["schemas"]["VlmCacheClearResponse"]>(
      "DELETE",
      `/api/groups/${encodeURIComponent(groupId)}/vlm/cache`,
    ),
};
