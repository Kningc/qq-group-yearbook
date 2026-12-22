import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import SearchView from "../features/search/SearchView.vue";
import { api } from "../shared/api/client";
import AvailabilityState from "../shared/components/AvailabilityState.vue";
import GlobalFilterBar from "../shared/components/GlobalFilterBar.vue";
import { useWorkbenchStore } from "../stores/workbench";

describe("Workbench M1 shared components", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders six-state availability labels and diagnostic reasons", () => {
    const w1 = mount(AvailabilityState, {
      props: { status: "MISSING_FIELD", reason: "视频 duration 全为 0" },
    });
    expect(w1.text()).toContain("源字段缺失");
    expect(w1.text()).toContain("视频 duration 全为 0");

    const w2 = mount(AvailabilityState, { props: { status: "VALID_ZERO" } });
    expect(w2.text()).toContain("真实为零 (0)");
  });

  it("renders GlobalFilterBar with datasets, interaction scopes, and timezone", () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.datasets = [
      {
        dataset_id: "ds_1",
        group_id: "grp_1",
        name: "测试群数据集",
        import_ids: ["imp_1"],
        created_at_ms: 1760000000000,
      },
    ];
    store.activeDatasetId = "ds_1";

    const wrapper = mount(GlobalFilterBar);
    expect(wrapper.text()).toContain("测试群数据集");
    expect(wrapper.text()).toContain("纯成员 (human_only)");
    expect(wrapper.text()).toContain("北京时间 (UTC+8)");
  });

  it("converts date limits using selected timezone and retains member/type on drilldown", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_1";
    store.filters.timezone = "UTC";
    store.filters.startDate = "2026-01-01";
    store.filters.endDate = "2026-01-01";
    store.filters.memberKey = "uid:u1";
    store.filters.elemType = "sticker";

    const p = store.activeFilterParams();
    expect(p.start_ts_ms).toBe(Date.UTC(2026, 0, 1));
    expect(p.end_ts_ms).toBe(Date.UTC(2026, 0, 2) - 1);

    const spy = vi.spyOn(api, "searchMessages").mockResolvedValue({
      dataset_id: "ds_1",
      total: 0,
      elapsed_ms: 1,
      query_plan: [],
      items: [],
    });
    await store.openWindowDrilldown("某日原文", { start_ts_ms: 100, end_ts_ms: 200 });
    expect(spy.mock.calls[0][1]).toMatchObject({
      start_ts_ms: 100,
      end_ts_ms: 200,
      member_keys: ["uid:u1"],
      elem_types: ["sticker"],
    });
  });

  it("clears previous dataset search results when switching datasets", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_A";

    vi.spyOn(api, "getMetrics").mockResolvedValue({
      dataset_id: "ds_B",
      domain: "all",
      metrics: {},
      members: {},
    });
    vi.spyOn(api, "searchMessages").mockResolvedValue({
      dataset_id: "ds_A",
      total: 1,
      elapsed_ms: 1,
      query_plan: [],
      items: [
        {
          msg_id: "1",
          ts_ms: 1000,
          seq_raw: "1",
          member_key: "uid:u1",
          sender_display_name: "甲",
          rendered_text: "DATASET_A_HIT",
          clean_text: "DATASET_A_HIT",
          is_valid: true,
          is_system: false,
          is_recalled: false,
        },
      ],
    });

    const wrapper = mount(SearchView);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("DATASET_A_HIT");

    await store.selectDataset("ds_B");
    await flushPromises();
    expect(wrapper.text()).not.toContain("DATASET_A_HIT");
  });

  it("ignores late metrics and context responses after switching datasets", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_A";

    let resolveOldMetrics!: () => void;
    const oldMetricsPromise = new Promise<Awaited<ReturnType<typeof api.getMetrics>>>((resolve) => {
      resolveOldMetrics = () =>
        resolve({
          dataset_id: "ds_A",
          domain: "all",
          metrics: {},
          members: {
            mA: {
              member_key: "mA",
              display_name: "A_MEMBER",
              is_bot_candidate: false,
              is_bot_confirmed: false,
              hide_in_share: false,
            },
          },
        });
    });

    vi.spyOn(api, "getMetrics")
      .mockReturnValueOnce(oldMetricsPromise)
      .mockResolvedValue({
        dataset_id: "ds_B",
        domain: "all",
        metrics: {},
        members: {
          mB: {
            member_key: "mB",
            display_name: "B_MEMBER",
            is_bot_candidate: false,
            is_bot_confirmed: false,
            hide_in_share: false,
          },
        },
      });

    const pendingA = store.refreshMetrics();
    await store.selectDataset("ds_B");
    expect(Object.keys(store.memberMap)).toEqual(["mB"]);

    resolveOldMetrics();
    await pendingA;
    expect(Object.keys(store.memberMap)).toEqual(["mB"]);
  });

  it("clears stale dataset A metrics and members while dataset B is loading or fails", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();

    let rejectB!: (reason: Error) => void;
    const pendingB = new Promise<Awaited<ReturnType<typeof api.getMetrics>>>((_, reject) => {
      rejectB = reject;
    });

    const makeEnvelope = (memberKey: string) => ({
      metric_id: "person.profiles",
      domain: "person",
      layer: "L1" as const,
      metric_class: "FACT" as const,
      evidence_tier: "recorded_fact" as const,
      availability: "OK" as const,
      compute_status: "SUCCEEDED" as const,
      cache_hit: false,
      tie_break_rule: "default",
      data: { profiles: [{ member_key: memberKey }] },
    });

    vi.spyOn(api, "getMetrics")
      .mockResolvedValueOnce({
        dataset_id: "ds_A",
        domain: "all",
        metrics: { "person.profiles": makeEnvelope("mA") },
        members: {
          mA: {
            member_key: "mA",
            display_name: "A_ONLY",
            is_bot_candidate: false,
            is_bot_confirmed: false,
            hide_in_share: false,
          },
        },
      })
      .mockReturnValueOnce(pendingB)
      .mockResolvedValueOnce({
        dataset_id: "ds_B",
        domain: "all",
        metrics: { "person.profiles": makeEnvelope("mB") },
        members: {
          mB: {
            member_key: "mB",
            display_name: "B_ONLY",
            is_bot_candidate: false,
            is_bot_confirmed: false,
            hide_in_share: false,
          },
        },
      });

    await store.selectDataset("ds_A");
    expect(Object.keys(store.memberMap)).toEqual(["mA"]);

    const switchPromise = store.selectDataset("ds_B");
    await flushPromises();
    expect(store.activeDatasetId).toBe("ds_B");
    expect(Object.keys(store.memberMap)).toEqual([]);
    expect(Object.keys(store.metrics)).toEqual([]);

    rejectB(new Error("HTTP 503"));
    await switchPromise;
    expect(store.activeDatasetId).toBe("ds_B");
    expect(store.error).toContain("503");
    expect(Object.keys(store.memberMap)).toEqual([]);
    expect(Object.keys(store.metrics)).toEqual([]);

    await store.refreshMetrics();
    expect(Object.keys(store.memberMap)).toEqual(["mB"]);
  });
});
