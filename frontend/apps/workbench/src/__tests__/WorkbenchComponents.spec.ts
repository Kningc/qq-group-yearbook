import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import SearchView from "../features/search/SearchView.vue";
import { api } from "../shared/api/client";
import AvailabilityState from "../shared/components/AvailabilityState.vue";
import FilterBar from "../app/FilterBar.vue";
import TrendsPanel from "../features/topics/TrendsPanel.vue";
import { useWorkbenchStore } from "../stores/workbench";
import { button } from "./helpers";

describe("Workbench shared components", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders six-state availability labels and diagnostic reasons", () => {
    const w1 = mount(AvailabilityState, {
      props: { status: "MISSING_FIELD", reason: "视频 duration 全为 0" },
    });
    expect(w1.text()).toContain("导出文件缺少这项数据");
    expect(w1.text()).toContain("视频 duration 全为 0");

    const w2 = mount(AvailabilityState, { props: { status: "VALID_ZERO" } });
    expect(w2.text()).toContain("确实为 0");
  });

  it("shows only the filters a page uses and counts again only once they are applied", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_1";
    const read = vi
      .spyOn(api, "getMetrics")
      .mockResolvedValue({ dataset_id: "ds_1", domain: "all", metrics: {}, members: {} });

    const wrapper = mount(FilterBar, { props: { filters: ["scope", "timezone"] } });
    await flushPromises();
    expect(wrapper.find('[aria-label="互动范围"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="时区"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="成员"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("北京时间");
    expect(wrapper.text()).not.toContain("清除筛选");

    wrapper.findAllComponents({ name: "ElSelect" })[0].vm.$emit("update:modelValue", "human_only");
    await flushPromises();
    expect(store.filters.interactionScope).toBe("all");
    expect(read).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("改好后点“应用”");
    await button(wrapper, "应用").trigger("click");
    await flushPromises();
    expect(store.filters.interactionScope).toBe("human_only");
    expect(read).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain("清除筛选");
    expect(button(wrapper, "应用").attributes("disabled")).toBeDefined();

    // A filter that is set but hidden here must not make this page look filtered.
    store.filters.interactionScope = "all";
    store.filters.memberKey = "uid:u1";
    await flushPromises();
    expect(wrapper.text()).not.toContain("清除筛选");

    // Leaving for a page with other filters drops a choice that was never applied.
    wrapper.findAllComponents({ name: "ElSelect" })[0].vm.$emit("update:modelValue", "bot_human");
    await flushPromises();
    await wrapper.setProps({ filters: ["timezone"] });
    expect(wrapper.text()).not.toContain("改好后点");
  });

  it("replaces old numbers by a loading state until the new ones are there", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_1";
    type Reply = Awaited<ReturnType<typeof api.getMetrics>>;
    const waiting: (() => void)[] = [];
    const reply = (domain: string, who: string): Reply => ({
      dataset_id: "ds_1",
      domain,
      metrics: {
        "word.overview": {
          metric_id: "word.overview",
          domain: "word",
          layer: "L2",
          metric_class: "FACT",
          evidence_tier: "recorded_fact",
          availability: "OK",
          compute_status: "SUCCEEDED",
          cache_hit: false,
          tie_break_rule: "",
          data: { cloud: [{ term: `${who}的词`, doc_freq: 3, rank: 1 }] },
        },
      },
      members: {},
    });
    vi.spyOn(api, "getMetrics").mockImplementation((_ds, domain, params) => {
      const who = params?.member_keys?.[0];
      if (!who) return Promise.resolve(reply(domain, "大家"));
      return new Promise((done) => waiting.push(() => done(reply(domain, who))));
    });
    const bar = mount(FilterBar, { props: { filters: ["member"] } });
    const page = mount(TrendsPanel);
    await flushPromises();
    expect(page.text()).toContain("大家的词");

    void store.applyFilters({ ...store.filters, memberKey: "甲" });
    await flushPromises();
    expect(page.text()).not.toContain("大家的词");
    expect(page.find(".el-skeleton").exists()).toBe(true);

    waiting.forEach((answer) => answer());
    await flushPromises();
    expect(page.text()).toContain("甲的词");

    // The button says so from the click until the last answer.
    waiting.length = 0;
    bar.findComponent({ name: "ElSelect" }).vm.$emit("update:modelValue", "乙");
    await flushPromises();
    await button(bar, "应用").trigger("click");
    await flushPromises();
    expect(bar.text()).toContain("正在统计");
    waiting.forEach((answer) => answer());
    await flushPromises();
    expect(bar.text()).not.toContain("正在统计");
    expect(page.text()).toContain("乙的词");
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
    expect(wrapper.find("mark").exists()).toBe(false);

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
