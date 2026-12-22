import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import TopicsLexiconView from "../features/topics/TopicsLexiconView.vue";
import { api, type DatasetMetricsResponse } from "../shared/api/client";
import { useWorkbenchStore } from "../stores/workbench";

describe("M2.1 TopicsLexiconView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders trends, lexicon audit rules + undo, and memory archaeology search", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_1";
    store.memberMap = {
      "uid:u1": {
        member_key: "uid:u1",
        display_name: "安全展示甲",
        is_bot_candidate: false,
        is_bot_confirmed: false,
        hide_in_share: false,
      },
    };

    vi.spyOn(api, "getMetrics").mockImplementation(async (_dsId, domain): Promise<DatasetMetricsResponse> => {
      if (domain === "topic") {
        return {
          dataset_id: "ds_1",
          domain: "topic",
          members: {},
          metrics: {
            "topic.trends": {
              metric_id: "topic.trends",
              domain: "topic",
              layer: "L2",
              metric_class: "FACT",
              evidence_tier: "recorded_fact",
              compute_status: "SUCCEEDED",
              availability: "OK",
              cache_hit: false,
              tie_break_rule: "default",
              data: {
                monthly: {
                  periods: [{ period: "2026-02", analyzable_text_count: 80 }],
                  series: [],
                  rising: [],
                  cooling: [],
                  new_entry: [
                    {
                      term: "黑神话",
                      curr_doc_freq: 12,
                      prev_doc_freq: 0,
                      curr_rate: 150,
                      prev_rate: 0,
                      delta_rate: 150,
                      growth_pct: null,
                      sample_msg_ids: ["m1"],
                    },
                  ],
                  comeback: [],
                },
                lifecycle: [
                  {
                    term: "黑神话",
                    total_doc_freq: 12,
                    first_period: "2026-01",
                    peak_period: "2026-02",
                    last_period: "2026-02",
                    active_period_count: 2,
                    gap_periods: [],
                    stage: "peaking",
                  },
                ],
                proper: {
                  candidates: [
                    {
                      term: "星灯茶会",
                      tf: 9,
                      unique_users: 3,
                      active_days: 3,
                      pmi: 4.2,
                      min_entropy: 1.3,
                      score: 21.5,
                      is_mixed: false,
                      sample_msg_ids: ["m1"],
                    },
                  ],
                },
              },
            },
          },
        };
      }
      if (domain === "meme") {
        return {
          dataset_id: "ds_1",
          domain: "meme",
          members: {},
          metrics: {
            "meme.overview": {
              metric_id: "meme.overview",
              domain: "meme",
              layer: "L2",
              metric_class: "FACT",
              evidence_tier: "recorded_fact",
              compute_status: "SUCCEEDED",
              availability: "OK",
              cache_hit: false,
              tie_break_rule: "default",
              data: {
                repeat: { top_chains: [] },
                numeric: [
                  {
                    rank: 1,
                    number: "666",
                    count: 9,
                    unique_users: 4,
                    active_days: 3,
                    bare_rate: 0.75,
                    sample_msg_ids: ["m1"],
                  },
                ],
              },
            },
          },
        };
      }
      return { dataset_id: "ds_1", domain, members: {}, metrics: {} };
    });

    vi.spyOn(api, "listPins").mockResolvedValue([]);
    vi.spyOn(api, "getLexicon").mockResolvedValue({
      group_id: "grp_1",
      lexicon_version: 1,
      rules: [],
      history: [],
    });
    const addSpy = vi.spyOn(api, "addLexiconRule").mockResolvedValue({
      group_id: "grp_1",
      lexicon_version: 2,
      rebuilt_fts_token_docs: 10,
      invalidated_cache_entries: 3,
      rules: [
        {
          rule_id: "lex_1",
          group_id: "grp_1",
          rule_type: "merge",
          source_term: "星灯茶会",
          target_terms: [],
          canonical_term: null,
          active: true,
          version_added: 2,
          created_at_ms: 1000,
        },
      ],
      history: [],
    });
    vi.spyOn(api, "searchMemory").mockResolvedValue({
      dataset_id: "ds_1",
      query: "星灯茶会",
      total_hits: 9,
      unique_speakers: 3,
      active_days: 3,
      first_observed_msg_id: "m1",
      first_observed_ts_ms: 1767225600000,
      first_observed_member_key: "uid:u1",
      daily_curve: [],
      peaks: [],
      top_users: [],
      first_context: [],
      first_context_target_index: 0,
      members: {},
      disclaimer: "首次观测不代表原创者",
    });

    const wrapper = mount(TopicsLexiconView);
    await flushPromises();

    expect(wrapper.text()).toContain("黑神话");
    expect(wrapper.text()).toContain("新入榜");
    expect(wrapper.text()).toContain("666");
    expect(wrapper.text()).toContain("冲顶期");

    // Switch to Lexicon tab and trigger 1-click merge
    const tabs = wrapper.findAll(".subnav button");
    await tabs[1].trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("星灯茶会");
    const mergeBtn = wrapper.findAll(".action-cell button")[0];
    await mergeBtn.trigger("click");
    await flushPromises();
    expect(addSpy).toHaveBeenCalledWith("grp_1", expect.objectContaining({ source_term: "星灯茶会" }));
    expect(wrapper.text()).toContain("L1 基础统计 0 重算");

    // Switch to Memory tab and search
    await tabs[2].trigger("click");
    await wrapper.find(".lex-form input").setValue("星灯茶会");
    await wrapper.find(".lex-form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("安全展示甲");
    expect(wrapper.text()).toContain("共命中 9 条");
  });

  it("discards late memory search response after switching dataset", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_a";

    vi.spyOn(api, "getMetrics").mockResolvedValue({
      dataset_id: "ds_a",
      domain: "word",
      members: {},
      metrics: {},
    });
    vi.spyOn(api, "listPins").mockResolvedValue([]);
    vi.spyOn(api, "getLexicon").mockResolvedValue({
      group_id: "grp_1",
      lexicon_version: 1,
      rules: [],
      history: [],
    });

    let resolveLate!: (val: Awaited<ReturnType<typeof api.searchMemory>>) => void;
    const latePromise = new Promise<Awaited<ReturnType<typeof api.searchMemory>>>((r) => {
      resolveLate = r;
    });
    vi.spyOn(api, "searchMemory").mockReturnValue(latePromise);

    const wrapper = mount(TopicsLexiconView);
    await flushPromises();
    await wrapper.findAll(".subnav button")[2].trigger("click");
    await wrapper.find(".lex-form input").setValue("火锅");
    await wrapper.find(".lex-form").trigger("submit");

    // Switch dataset BEFORE ds_a's memory response arrives
    store.activeDatasetId = "ds_b";
    await flushPromises();

    // Now resolve ds_a's late response -> MUST be ignored!
    resolveLate({
      dataset_id: "ds_a",
      query: "火锅",
      total_hits: 99,
      unique_speakers: 2,
      active_days: 1,
      first_observed_msg_id: "m_a",
      first_observed_ts_ms: 1767225600000,
      first_observed_member_key: "uid:a1",
      daily_curve: [],
      peaks: [],
      top_users: [],
      first_context: [],
      first_context_target_index: 0,
      members: {
        "uid:a1": {
          member_key: "uid:a1",
          display_name: "过期成员A",
          is_bot_candidate: false,
          is_bot_confirmed: false,
          hide_in_share: false,
        },
      },
      disclaimer: "首次观测",
    });
    await flushPromises();
    expect(wrapper.text()).not.toContain("过期成员A");
    expect(wrapper.find(".first-card").exists()).toBe(false);
  });

  it("ignores late pin create and delete responses from previous dataset after switching", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_a";

    vi.spyOn(api, "getMetrics").mockResolvedValue({
      dataset_id: "ds_a",
      domain: "word",
      members: {},
      metrics: {},
    });
    vi.spyOn(api, "getLexicon").mockResolvedValue({
      group_id: "grp_1",
      lexicon_version: 1,
      rules: [],
      history: [],
    });
    vi.spyOn(api, "listPins").mockImplementation(async (dsId) =>
      dsId === "ds_b"
        ? [
            {
              pin_id: "pin_b",
              group_id: "grp_1",
              dataset_id: "ds_b",
              source_type: "memory_term",
              title: "B专属钉选",
              summary: "B摘要",
              start_ts_ms: 1000,
              end_ts_ms: 2000,
              created_at_ms: 3000,
            },
          ]
        : [
            {
              pin_id: "pin_a_existing",
              group_id: "grp_1",
              dataset_id: "ds_a",
              source_type: "memory_term",
              title: "A原有钉选",
              summary: "A摘要",
              start_ts_ms: 1000,
              end_ts_ms: 2000,
              created_at_ms: 3000,
            },
          ],
    );
    vi.spyOn(api, "searchMemory").mockResolvedValue({
      dataset_id: "ds_a",
      query: "A_ONLY",
      total_hits: 3,
      unique_speakers: 2,
      active_days: 1,
      first_observed_msg_id: "m1",
      first_observed_ts_ms: 1767225600000,
      first_observed_member_key: "uid:a1",
      daily_curve: [],
      peaks: [],
      top_users: [],
      first_context: [],
      first_context_target_index: 0,
      members: {},
      disclaimer: "首次观测",
    });

    let resolveCreate!: (val: Awaited<ReturnType<typeof api.createPin>>) => void;
    vi.spyOn(api, "createPin").mockReturnValue(
      new Promise((r) => {
        resolveCreate = r;
      }),
    );
    let resolveDelete!: (val: { deleted: boolean }) => void;
    vi.spyOn(api, "deletePin").mockReturnValue(
      new Promise((r) => {
        resolveDelete = r;
      }),
    );

    const wrapper = mount(TopicsLexiconView);
    await flushPromises();
    await wrapper.findAll(".subnav button")[2].trigger("click");
    await wrapper.find(".lex-form input").setValue("A_ONLY");
    await wrapper.find(".lex-form").trigger("submit");
    await flushPromises();

    // Trigger both createPin and deletePin on ds_a (both held in-flight)
    await wrapper.findAll(".btn-primary")[1].trigger("click");
    await wrapper.find(".rule-list .link-btn").trigger("click");

    // Switch to ds_b before either resolves
    store.activeDatasetId = "ds_b";
    await flushPromises();
    expect(wrapper.text()).toContain("B专属钉选");
    expect(wrapper.text()).not.toContain("A_ONLY");

    // Resolve ds_a's delayed create & delete -> ds_b list MUST remain untouched!
    resolveCreate({
      pin_id: "pin_a_new",
      group_id: "grp_1",
      dataset_id: "ds_a",
      source_type: "memory_term",
      title: "群聊记忆：「A_ONLY」首次观测与高峰",
      summary: "共命中 3 条",
      start_ts_ms: 1767225600000,
      end_ts_ms: 1767225600000,
      created_at_ms: 4000,
    });
    resolveDelete({ deleted: true });
    await flushPromises();

    expect(wrapper.text()).toContain("B专属钉选");
    expect(wrapper.text()).not.toContain("A_ONLY");
  });
});
