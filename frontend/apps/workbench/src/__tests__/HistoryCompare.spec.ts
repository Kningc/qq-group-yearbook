import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CompareView from "../features/compare/CompareView.vue";
import ContributionWaterfall from "../features/compare/ContributionWaterfall.vue";
import ConflictAuditDrawer from "../features/imports/ConflictAuditDrawer.vue";
import ImportsView from "../features/imports/ImportsView.vue";
import {
  api,
  type CompareDatasetsResponse,
  type ComparePeriodsResponse,
  type ConflictAuditResponse,
  type DatasetDto,
  type DecompositionDto,
  type ImportRecordDto,
  type MemberDto,
  type ObservationHistoryResponse,
} from "../shared/api/client";
import { formatSigned } from "../shared/labels";
import { msToZonedInput, zonedDateTimeToMs } from "../shared/time";
import { useWorkbenchStore } from "../stores/workbench";
import { button, openTab, page } from "./helpers";

const T0 = 1_766_000_000_123;

function imp(id: string, over: Partial<ImportRecordDto> = {}): ImportRecordDto {
  return {
    import_id: id,
    group_id: "g1",
    source_label: `导出 ${id}`,
    source_type: "chunked_jsonl",
    manifest_hash: id,
    export_time_ms: T0,
    export_time_source: "parsed_from_dir_name",
    export_time_confidence: "inferred",
    input_record_count: 10,
    parsed_record_count: 10,
    duplicate_record_count: 0,
    status: "committed",
    imported_at_ms: T0,
    ...over,
  } as ImportRecordDto;
}

function dataset(id: string, imports = ["a", "b"], group = "g1"): DatasetDto {
  return { dataset_id: id, group_id: group, name: `数据集 ${id}`, import_ids: imports, created_at_ms: T0 };
}

function member(key: string, name: string): MemberDto {
  return {
    member_key: key,
    display_name: name,
    is_bot_candidate: false,
    is_bot_confirmed: false,
    hide_in_share: false,
  };
}

function groupContribution(
  group: "continuing" | "lost" | "new",
  key: string,
  a: number,
  b: number,
  contribution: number,
): DecompositionDto["groups"][number] {
  return {
    group,
    member_count: 1,
    value_a: a,
    value_b: b,
    contribution,
    share_of_delta: null,
    top_members: [
      {
        member_key: key,
        display_name: key,
        value_a: a,
        value_b: b,
        contribution,
        share_of_delta: null,
        share_of_group: 1,
      },
    ],
    others_count: 0,
    others_contribution: 0,
  };
}

const TOTAL: DecompositionDto = {
  value_a: 50,
  value_b: 60,
  delta: 10,
  residual: 0,
  reference: "not_needed",
  groups: [
    groupContribution("continuing", "m1", 40, 40, 0),
    groupContribution("lost", "m2", 10, 0, -10),
    groupContribution("new", "m3", 0, 20, 20),
  ],
};

const buckets = (n: number) => ({
  buckets: Array.from({ length: n }, (_, bucket) => ({
    bucket,
    count_a: 1,
    count_b: 2,
    delta: 1,
    share_a: 1 / n,
    share_b: 1 / n,
    per_day_a: 0.1,
    per_day_b: 0.2,
    delta_per_day: 0.1,
  })),
  rank_basis: "delta" as const,
  top_increase: [0],
  top_decrease: [],
  distribution_shift: 0,
});

function comparison(over: Partial<ComparePeriodsResponse> = {}): ComparePeriodsResponse {
  const side = (label: string, start: number) => ({
    label,
    start_date: "2025-10-10",
    end_date: "2025-10-19",
    start_ts_ms: start,
    end_ts_ms: start + 100,
    calendar_days: 10,
    active_days: 9,
  });
  return {
    algorithm_version: "4.0.0",
    dataset_id: "ds",
    preset: "halves",
    interaction_scope: "all",
    timezone: "Asia/Shanghai",
    period_a: side("基期", 1000),
    period_b: side("对比期", 2000),
    checks: [
      {
        code: "PERIOD_LENGTH",
        label: "自然日数",
        level: "warn",
        message: "两期不等长",
        value_a: "10 天",
        value_b: "8 天",
      },
    ],
    metrics: [
      {
        key: "valid_message_count",
        label: "有效发言",
        section: "volume",
        unit: "count",
        value_a: 0,
        value_b: 60,
        delta: 60,
        pct_change: null,
        pct_reason: "BASE_ZERO",
        availability: "OK",
      },
    ],
    composition: [
      { key: "text", label: "纯文本", count_a: 50, count_b: 60, share_a: 1, share_b: 1, delta_share: 0 },
    ],
    hours: buckets(24),
    weekdays: buckets(7),
    explanation: {
      availability: "OK",
      evidence_tier: "recorded_fact",
      disclaimer: "统计贡献分解（记录事实），不作因果断言。",
      total: TOTAL,
      per_capita: { ...TOTAL, reference: "continuing_mean" },
      topics: {
        availability: "OK",
        analyzable_a: 50,
        analyzable_b: 50,
        rising: [],
        cooling: [],
        entered: [
          {
            term: "露营",
            count_a: 0,
            count_b: 20,
            rate_a: 0,
            rate_b: 400,
            delta_rate: 400,
            pct_change: null,
            rank_a: null,
            rank_b: 1,
            users_a: 0,
            users_b: 2,
          },
        ],
        exited: [],
      },
      network: {
        availability: "INSUFFICIENT_SAMPLE",
        diagnostic_reason: "互动不足",
        interactions_a: 1,
        interactions_b: 1,
        increased_pairs: [],
        decreased_pairs: [],
        core_changes: [],
      },
    },
    members: { m1: member("m1", "甲"), m2: member("m2", "乙"), m3: member("m3", "丁") },
    ...over,
  };
}

describe("History and comparison", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeGroupId = "g1";
    store.activeDatasetId = "ds";
    store.groups = [{ group_id: "g1", group_name: "测试群" } as (typeof store.groups)[number]];
    store.imports = [imp("a"), imp("b", { export_time_confidence: "low" })];
    store.datasets = [dataset("ds")];
    vi.spyOn(store, "selectGroup").mockResolvedValue();
    vi.spyOn(store, "selectDataset").mockResolvedValue();
  });
  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("round-trips wall-clock time through the selected timezone", () => {
    for (const tz of ["Asia/Shanghai", "UTC", "America/Los_Angeles"]) {
      expect(zonedDateTimeToMs(msToZonedInput(T0, tz), tz)).toBe(T0 - 123);
    }
    expect(formatSigned(-0.001)).toBe("0");
  });

  it("previews and creates a merged dataset, then recovers from a failed preview", async () => {
    const preview = vi
      .spyOn(api, "previewMerge")
      .mockRejectedValueOnce(new Error("HTTP 503"))
      .mockResolvedValue({
        algorithm_version: "4.0.0",
        dataset: null,
        counts: {
          input_record_count: 10,
          parsed_record_count: 10,
          duplicate_record_count: 4,
          unique_message_count: 6,
          valid_message_count: 5,
          analyzable_text_message_count: 4,
          malformed_record_count: 0,
          text_elem_message_count: 4,
          markdown_elem_message_count: 0,
        },
        unique_message_count: 6,
        overlapped_message_count: 4,
        overlap_rate: 4 / 6,
        conflict_message_count: 2,
        window_excluded_record_count: 7,
        imports: [],
        contributions: [],
        overlaps: [],
      });
    const create = vi.spyOn(api, "createDataset").mockResolvedValue(dataset("new"));
    const w = mount(ImportsView);
    const builder = w.get('[data-testid="merge-builder"]');
    await builder.findAll('input[type="checkbox"]')[0].setValue(true);
    await flushPromises();
    expect(builder.text()).toContain("HTTP 503");

    await builder.findAll('input[type="checkbox"]')[1].setValue(true);
    await flushPromises();
    expect(preview.mock.lastCall).toEqual(["g1", expect.objectContaining({ import_ids: ["a", "b"] })]);
    expect(builder.text()).not.toContain("HTTP 503");
    expect(builder.get('[data-testid="merge-preview"]').text()).toContain("66.7%");
    expect(builder.text()).toMatch(/另有 7\s+条记录在所选时间之外/);
    await button(builder, "创建数据集").trigger("click");
    await flushPromises();
    expect(create.mock.calls[0][0]).toMatchObject({ group_id: "g1", import_ids: ["a", "b"] });
    expect(w.text()).toContain("已创建数据集");
  });

  it("takes a part of the time out of a dataset, and says when nothing is in it", async () => {
    const store = useWorkbenchStore();
    store.groups = [{ group_id: "g1", group_name: "测试群", timezone: "Asia/Shanghai" } as (typeof store.groups)[number]];
    store.datasets = [
      { ...dataset("ds", ["a"]), start_ts_ms: null, end_ts_ms: null },
      { ...dataset("w", ["a"]), start_ts_ms: Date.UTC(2025, 11, 31, 16), end_ts_ms: Date.UTC(2026, 0, 31, 16) - 1 },
    ];
    const answer = (unique: number) => ({
      counts: { unique_message_count: unique },
      window_excluded_record_count: 3,
      first_ts_ms: Date.UTC(2025, 10, 1),
      last_ts_ms: Date.UTC(2026, 11, 23),
      contributions: [],
      overlaps: [],
    });
    const preview = vi.spyOn(api, "previewMerge").mockResolvedValue(answer(5) as never);
    const create = vi.spyOn(api, "createDataset").mockResolvedValue(dataset("new"));
    const update = vi.spyOn(api, "updateDataset").mockResolvedValue(dataset("w"));
    const w = mount(ImportsView);
    const rows = w.get('[data-testid="datasets"]').findAll("li");
    expect(rows[0].text()).toContain("全部时间");
    expect(rows[1].text()).toContain("只看 2026-01-01 到 2026-01-31");

    await button(rows[0], "截取一段时间").trigger("click");
    await flushPromises();
    const builder = w.get('[data-testid="merge-builder"]');
    expect(builder.text()).toContain("从 2025-11-01 到 2026-12-23");
    const choose = async (days: string[] | null) => {
      w.getComponent({ name: "ElDatePicker" }).vm.$emit("update:modelValue", days);
      await flushPromises();
    };
    preview.mockResolvedValue(answer(0) as never);
    await choose(["2026-05-01", "2026-05-02"]);
    expect(builder.text()).toContain("这段时间里没有消息");
    expect(button(builder, "创建数据集").attributes("disabled")).toBeDefined();

    preview.mockResolvedValue(answer(5) as never);
    await choose(["2026-03-01", "2026-03-31"]);
    const march = { start_ts_ms: Date.UTC(2026, 1, 28, 16), end_ts_ms: Date.UTC(2026, 2, 31, 16) - 1 };
    expect(preview.mock.lastCall?.[1]).toMatchObject(march);
    await button(builder, "创建数据集").trigger("click");
    await flushPromises();
    expect(create.mock.calls[0][0]).toMatchObject({ name: "测试群 2026-03-01 ~ 2026-03-31", import_ids: ["a"], ...march });

    // Editing keeps the window unless it is changed, and an empty box means all of the time.
    await button(w.get('[data-testid="datasets"]').findAll("li")[1], "编辑").trigger("click");
    await flushPromises();
    await choose(null);
    await button(builder, "保存修改").trigger("click");
    await flushPromises();
    expect(update.mock.calls[0][1]).toMatchObject({ clear_window: true });
    expect(update.mock.calls[0][1]).not.toHaveProperty("start_ts_ms");
  });

  it("confirms the shown export time without losing precision", async () => {
    const patch = vi.spyOn(api, "patchExportTime").mockResolvedValue({
      import_record: imp("a", { export_time_confidence: "high" }),
      recalculated_message_count: 4,
      changed_active_variant_count: 2,
      refreshed_observation_count: 3,
      removed_pin_count: 1,
    });
    const w = mount(ImportsView);
    await w.findAll("button").find((b) => b.text() === "确认时间")!.trigger("click");
    await w.get('[role="dialog"] .el-button--primary').trigger("click");
    await flushPromises();
    expect(patch).toHaveBeenCalledWith("a", { export_time_ms: T0, override_declared: false });
    expect(w.find('[role="dialog"]').exists()).toBe(false);
    expect(w.text()).toContain("2 条消息改用了另一份导入的版本");
    expect(w.text()).toContain("1 条收藏引用的原文已不是当前版本");
  });

  it("requires an explicit override before replacing a declared export time", async () => {
    const store = useWorkbenchStore();
    store.imports = [
      imp("a", { export_time_source: "declared_in_file", export_time_confidence: "high" }),
    ];
    const w = mount(ImportsView);
    await w.findAll("button").find((b) => b.text() === "修正时间")!.trigger("click");
    const save = w.get('[role="dialog"] .el-button--primary');
    expect(save.attributes("disabled")).toBeDefined();
    await w.get('[role="dialog"] input[type="checkbox"]').setValue(true);
    expect(save.attributes("disabled")).toBeUndefined();
  });

  it("always confirms deletion with its impact and blocks it when the impact is unknown", async () => {
    const impact = vi
      .spyOn(api, "getDeleteImpact")
      .mockRejectedValueOnce(new Error("HTTP 500"))
      .mockResolvedValue({
        import_id: "a",
        exclusive_message_count: 1,
        shared_message_count: 4,
        variant_rollback_count: 2,
        exclusive_asset_count: 0,
        exclusive_member_count: 1,
        datasets: [{ dataset_id: "ds", name: "合并", remaining_import_count: 1 }],
        plans: [
          { plan_id: "p", title: "年度报告", status: "frozen" },
          { plan_id: "d", title: "未完草稿", status: "editing" },
        ],
        uncertain_plans: [{ plan_id: "u", title: "来源不明的旧报告", status: "frozen" }],
      });
    const del = vi.spyOn(api, "deleteImport").mockResolvedValue({ deleted: true, import_id: "a" });
    const w = mount(ImportsView);
    await w.findAll("button").find((b) => b.text() === "删除")!.trigger("click");
    await flushPromises();
    const dialog = w.get('[role="dialog"]');
    expect(dialog.text()).toContain("暂不能删除");
    expect(dialog.find(".el-button--danger").exists()).toBe(false);
    await dialog.findAll("button").find((b) => b.text() === "重试")!.trigger("click");
    await flushPromises();
    expect(impact).toHaveBeenCalledTimes(2);
    expect(dialog.text()).toContain("有 1 份冻结报告引用了这份导入：年度报告");
    expect(dialog.text()).toContain("草稿会一并删除：未完草稿");
    expect(dialog.get('[data-testid="uncertain-plans"]').text()).toMatch(
      /来源不明的旧报告.*不会被自动删除/s,
    );
    expect(del).not.toHaveBeenCalled();
    await dialog.findAll("button").find((b) => b.text().includes("保留冻结报告"))!.trigger("click");
    await flushPromises();
    expect(del).toHaveBeenCalledWith("a", false);
  });

  it("shows conflicting versions with the effective one and its reason", async () => {
    const base: ConflictAuditResponse = {
      algorithm_version: "4.0.0",
      dataset_id: "ds",
      category: "message_fact",
      totals: { message_fact: 1, field_completion: 0, identity_observation: 1, media_path: 0 },
      total: 1,
      imports: [imp("a"), imp("b")],
      messages: [],
      identities: [],
      media_paths: [],
      members: {},
    };
    const variant = {
      is_system: false,
      ts_ms: T0,
      member_key: "m1",
      sender_display_name: "甲",
      reply_to_msg_id: null,
      element_types: ["text"],
    };
    const audit = vi.spyOn(api, "getConflictAudit").mockImplementation(async (_id, p) =>
      p.category === "message_fact"
        ? {
            ...base,
            messages: [
              {
                msg_id: "1001",
                ts_ms: T0,
                category: "message_fact",
                contradicting_fields: ["is_recalled"],
                completing_fields: [],
                effective_import_id: "b",
                decided_by: "export_time",
                decision_text: "导出时间更晚",
                variants: [
                  { ...variant, variant_hash: "2", import_ids: ["b"], is_effective: true, is_recalled: true, rendered_text: "" },
                  { ...variant, variant_hash: "1", import_ids: ["a"], is_effective: false, is_recalled: false, rendered_text: "原来的话" },
                ],
              },
            ],
          }
        : {
            ...base,
            category: p.category,
            identities: [
              {
                member_key: "m1",
                display_name: "甲",
                field_type: "group_card",
                values_by_import: { a: ["旧名片"], b: ["新名片"] },
              },
            ],
          },
    );
    mount(ConflictAuditDrawer, { props: { dataset: dataset("ds") } });
    await flushPromises();
    expect(page().get(".variant--active").text()).toContain("[已撤回]");
    expect(page().text()).toContain("原来的话");
    expect(page().text()).toContain("导出时间更晚");
    await page().findAll('[role="tab"]')[2].trigger("click");
    await flushPromises();
    expect(audit).toHaveBeenLastCalledWith("ds", expect.objectContaining({ category: "identity_observation" }));
    expect(page().text()).toContain("新名片");
    expect(page().text()).not.toContain("原来的话");
  });

  it("renders the exact waterfall and opens evidence with the same predicate", async () => {
    vi.spyOn(api, "getPeriodOptions").mockResolvedValue({
      coverage_start: "2025-10-10",
      coverage_end: "2025-10-29",
      coverage_days: 20,
      complete_months: [],
      complete_weeks: [],
      available_presets: ["halves", "custom"],
    });
    const compare = vi
      .spyOn(api, "comparePeriods")
      .mockRejectedValueOnce(new Error("HTTP 500"))
      .mockResolvedValue(comparison());
    const evidence = vi
      .spyOn(api, "listCompareEvidence")
      .mockResolvedValue({ dataset_id: "ds", total: 20, items: [] });
    const w = mount(CompareView);
    await flushPromises();
    expect(w.get('[role="alert"]').text()).toContain("HTTP 500");
    await w.get('[role="alert"] button').trigger("click");
    await flushPromises();

    expect(w.text()).toContain("不作因果断言");
    expect(w.text()).toContain("前一段为 0，不计算");
    expect(w.get('[data-testid="comparability"]').text()).toContain("两期不等长");
    expect(w.get('[data-testid="network"]').text()).toContain("互动不足");
    const bars = w.findAll('[data-testid="waterfall"] [data-bar]').map((b) => b.attributes("aria-label"));
    expect(bars).toEqual([
      "前一段：50",
      "持续发言 1 人：0",
      "不再发言 1 人：\u221210",
      "新增发言 1 人：+20",
      "后一段：60",
    ]);
    await w.get('[data-bar="new"]').trigger("click");
    expect(w.get('[data-testid="contributors"]').text()).toContain("丁");
    await w.get('[data-testid="contributors"] .evidence').trigger("click");
    expect(evidence.mock.lastCall?.[0]).toMatchObject({
      dataset_id: "ds",
      start_ts_ms: 2000,
      end_ts_ms: 2100,
      member_key: "m3",
      interaction_scope: "all",
    });
    await w.get('[data-testid="topics"] .evidence').trigger("click");
    expect(evidence.mock.lastCall?.[0]).toMatchObject({ term: "露营" });

    useWorkbenchStore().filters.interactionScope = "human_only";
    await flushPromises();
    expect(compare.mock.lastCall?.[0]).toMatchObject({ interaction_scope: "human_only" });
  });

  it("shows a degraded state instead of a chart when a period is empty", async () => {
    vi.spyOn(api, "getPeriodOptions").mockResolvedValue({
      coverage_start: "2025-10-10",
      coverage_end: "2025-10-29",
      coverage_days: 20,
      complete_months: [],
      complete_weeks: [],
      available_presets: ["halves", "custom"],
    });
    vi.spyOn(api, "comparePeriods").mockResolvedValue(
      comparison({
        explanation: {
          availability: "NOT_APPLICABLE",
          diagnostic_reason: "至少一期没有有效发言",
          evidence_tier: "recorded_fact",
          disclaimer: "统计贡献分解（记录事实），不作因果断言。",
          total: null,
          per_capita: null,
          topics: null,
          network: null,
        },
      }),
    );
    const w = mount(CompareView);
    await flushPromises();
    expect(w.find('[data-testid="waterfall"]').exists()).toBe(false);
    expect(w.get('[data-testid="explanation"]').text()).toContain("至少一期没有有效发言");
  });

  it("keeps the waterfall baseline at zero when a per-capita step dips below it", () => {
    const w = mount(ContributionWaterfall, {
      props: {
        data: {
          ...TOTAL,
          value_a: 2,
          value_b: 1,
          delta: -1,
          groups: [
            groupContribution("continuing", "m1", 1, 1, -5),
            groupContribution("lost", "m2", 1, 0, 4),
            groupContribution("new", "m3", 0, 1, 0),
          ],
        },
        labelA: "基期",
        labelB: "对比期",
        selected: "lost",
      },
    });
    for (const rect of w.findAll("rect:not(.hit)")) {
      const y = Number(rect.attributes("y"));
      expect(y).toBeGreaterThanOrEqual(26);
      expect(y + Number(rect.attributes("height"))).toBeLessThanOrEqual(213);
    }
  });

  it("downgrades observations without inventing an order, then shows ordered changes", async () => {
    const point = (id: string, value: string) => ({
      import_id: id,
      source_label: id,
      observed_at_ms: T0,
      observed_time_source: "file_mtime" as const,
      observed_time_confidence: "low" as const,
      status: "observed" as const,
      values: [value],
    });
    const track: ObservationHistoryResponse["tracks"][number] = {
      member_key: "m1",
      display_name: "甲",
      field_type: "title",
      has_difference: true,
      points: [point("a", "旧头衔"), point("b", "新头衔")],
      transitions: [],
    };
    const snapshot: ObservationHistoryResponse = {
      algorithm_version: "4.0.0",
      dataset_id: "ds",
      mode: "unordered_snapshots",
      downgrade_reason: "存在低可信导出时间",
      disclaimer: "观测时间不是改名时间",
      imports: [imp("a"), imp("b")],
      tracks: [track],
      members: {},
    };
    vi.spyOn(api, "getPeriodOptions").mockReturnValue(new Promise(() => undefined));
    vi.spyOn(api, "getObservationHistory")
      .mockResolvedValueOnce(snapshot)
      .mockResolvedValue({
        ...snapshot,
        mode: "ordered",
        downgrade_reason: null,
        tracks: [
          {
            ...track,
            transitions: [
              {
                from_import_id: "a",
                to_import_id: "b",
                from_observed_at_ms: T0,
                to_observed_at_ms: T0 + 1000,
                from_values: ["旧头衔"],
                to_values: ["新头衔"],
              },
            ],
          },
        ],
      });
    const w = mount(CompareView);
    await openTab(w, "名片与头衔");
    await flushPromises();
    expect(w.text()).toContain("不分先后");
    expect(w.text()).toContain("存在低可信导出时间");
    expect(w.text()).not.toContain("→");
    await w.get('input[type="checkbox"]').setValue(false);
    await flushPromises();
    expect(w.text()).toContain("旧头衔 → 新头衔");
  });

  it("compares datasets across groups with an isolation notice and no drilldown", async () => {
    vi.spyOn(api, "getPeriodOptions").mockReturnValue(new Promise(() => undefined));
    vi.spyOn(api, "listGroups").mockResolvedValue([
      { group_id: "g1", group_name: "甲群" },
      { group_id: "g2", group_name: "乙群" },
    ] as Awaited<ReturnType<typeof api.listGroups>>);
    vi.spyOn(api, "listDatasets").mockImplementation(async (g) => [
      dataset(g === "g1" ? "ds" : "ds2", ["a"], g),
    ]);
    const c = comparison();
    const side = (id: string, group: string): CompareDatasetsResponse["side_a"] => ({
      dataset_id: id,
      dataset_name: id,
      group_id: group,
      group_name: `群 ${group}`,
      timezone: "Asia/Shanghai",
      import_count: 1,
      first_date: "2025-10-10",
      last_date: "2025-10-29",
      span_days: 20,
      active_days: 20,
      concentration: { speaker_count: 4, top1_share: 0.4, gini: 0.3 },
    });
    const compare = vi.spyOn(api, "compareDatasets").mockResolvedValue({
      algorithm_version: "4.0.0",
      interaction_scope: "all",
      same_group: false,
      identity_isolation: "strict",
      member_level_available: false,
      evidence_tier: "recorded_fact",
      side_a: side("ds", "g1"),
      side_b: side("ds2", "g2"),
      checks: c.checks,
      metrics: c.metrics,
      composition: c.composition,
      hours: c.hours,
      weekdays: c.weekdays,
      overlap_days: 20,
      shared_import_count: null,
      shared_message_count: null,
    });
    const w = mount(CompareView);
    await openTab(w, "两个群");
    await flushPromises();
    expect(compare.mock.calls[0][0]).toMatchObject({ dataset_a: "ds", dataset_b: "ds2" });
    expect(w.get('[data-testid="isolation"]').text()).toContain("成员互相隔离");
    expect(w.get('[data-testid="sides"]').text()).toContain("两个不同的群");
    expect(w.find(".evidence").exists()).toBe(false);
    expect(w.find(".member-name").exists()).toBe(false);
  });
});
