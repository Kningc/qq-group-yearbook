import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import NetworkEvolutionView from "../features/network/NetworkEvolutionView.vue";
import { api } from "../shared/api/client";
import { useWorkbenchStore } from "../stores/workbench";

describe("NetworkEvolutionView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders full-graph metrics, edge drilldown into pair compare, evolution, and PNG export", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_net";

    const safeMembers = {
      "uid:u1": {
        member_key: "uid:u1",
        display_name: "核心甲",
        is_bot_candidate: false,
        is_bot_confirmed: false,
        hide_in_share: false,
      },
      "uid:u2": {
        member_key: "uid:u2",
        display_name: "搭档乙",
        is_bot_candidate: false,
        is_bot_confirmed: false,
        hide_in_share: false,
      },
    };

    vi.spyOn(api, "getNetwork").mockResolvedValue({
      dataset_id: "ds_net",
      scope: "all",
      layer: "merged",
      min_weight: 1,
      availability: "OK",
      partition: { all: 6, human_only: 6, bot_human: 0, bot_bot: 0 },
      reconciliation_ok: true,
      summary: {
        node_count: 3,
        isolated_node_count: 1,
        density: 0.3333,
        avg_clustering: 0.5,
        closed_triangles: 0,
        reciprocity: 1.0,
        community_count: 1,
      },
      nodes: [
        {
          member_key: "uid:u1",
          in_degree: 1,
          out_degree: 1,
          weighted_in_degree: 3,
          weighted_out_degree: 3,
          pagerank: 0.45,
          betweenness: 0.2,
          closeness: 0.5,
          clustering: 0.5,
          community_id: 0,
          is_isolated: false,
        },
        {
          member_key: "uid:u2",
          in_degree: 1,
          out_degree: 1,
          weighted_in_degree: 3,
          weighted_out_degree: 3,
          pagerank: 0.45,
          betweenness: 0.2,
          closeness: 0.5,
          clustering: 0.5,
          community_id: 0,
          is_isolated: false,
        },
      ],
      communities: [{ community_id: 0, size: 2, members: ["uid:u1", "uid:u2"] }],
      bridge_members: [],
      view_edges: [{ source: "uid:u1", target: "uid:u2", weight: 3, directed: true }],
      total_layer_edges: 1,
      members: safeMembers,
    });

    vi.spyOn(api, "getNetworkEvolution").mockResolvedValue({
      dataset_id: "ds_net",
      availability: "OK",
      granularity: "monthly",
      scope: "all",
      periods: [
        {
          period: "2026-01",
          edge_count: 2,
          community_count: 1,
          core_members: [{ member_key: "uid:u1", pagerank: 0.5 }],
          top_pairs: [{ member_a: "uid:u1", member_b: "uid:u2", weight: 3 }],
        },
        {
          period: "2026-02",
          edge_count: 4,
          community_count: 1,
          core_members: [{ member_key: "uid:u2", pagerank: 0.55 }],
          top_pairs: [{ member_a: "uid:u1", member_b: "uid:u2", weight: 4 }],
        },
      ],
      core_trajectories: [],
      pair_trajectories: [
        {
          member_a: "uid:u1",
          member_b: "uid:u2",
          points: [
            { period: "2026-01", weight: 3, per_day: 0.0968 },
            { period: "2026-02", weight: 4, per_day: 0.1429 },
          ],
        },
      ],
      members: safeMembers,
    });

    const pairSpy = vi.spyOn(api, "getPairComparison").mockResolvedValue({
      dataset_id: "ds_net",
      scope: "all",
      member_a: "uid:u1",
      member_b: "uid:u2",
      total_interactions: 6,
      a_to_b: { total: 3, at: 1, reply: 2, both: 0 },
      b_to_a: { total: 3, at: 2, reply: 1, both: 0 },
      reciprocity_balance: 1.0,
      direction_diff: 0,
      latency_a_replies_b: { count: 2, median_ms: 5000 },
      latency_b_replies_a: { count: 1, median_ms: 8000 },
      shared_topics: [{ term: "算法", member_a_tf: 4, member_b_tf: 3 }],
      representative_messages: [
        {
          msg_id: "m1",
          ts_ms: 1000,
          seq_raw: "1",
          member_key: "uid:u1",
          sender_display_name: "核心甲",
          rendered_text: "算法测试",
          clean_text: "算法测试",
          is_valid: true,
          is_system: false,
          is_recalled: false,
        },
      ],
      members: safeMembers,
    });

    const wrapper = mount(NetworkEvolutionView);
    await flushPromises();

    expect(wrapper.text()).toContain("0.333");
    expect(wrapper.text()).toContain("核心甲");
    expect(wrapper.text()).toContain("视图筛边与换布局绝不改变下方全图指标");

    // Click PNG export button
    await wrapper.get(".toolbar .btn-primary").trigger("click");
    expect(wrapper.text()).toContain("network_ds_net_all_merged.png");

    // Click edge drilldown -> switches to Pair Comparison
    await wrapper.get(".link-btn").trigger("click");
    await flushPromises();
    expect(pairSpy).toHaveBeenCalledWith("ds_net", "uid:u1", "uid:u2", expect.any(Object));
    expect(wrapper.text()).toContain("算法测试");
    expect(wrapper.text()).toContain("5.0 秒");
  });

  it("clears stale pair comparison messages and discards late responses on dataset switch", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds_a";

    const makeNet = (dsId: string, m1: string, m2: string, n1: string, n2: string) => ({
      dataset_id: dsId,
      scope: "all" as const,
      layer: "merged",
      min_weight: 1,
      availability: "OK" as const,
      partition: { all: 4, human_only: 4, bot_human: 0, bot_bot: 0 },
      reconciliation_ok: true,
      summary: { node_count: 2 },
      nodes: [
        {
          member_key: m1,
          in_degree: 1,
          out_degree: 1,
          weighted_in_degree: 2,
          weighted_out_degree: 2,
          pagerank: 0.5,
          betweenness: 0,
          closeness: 1,
          clustering: 0,
          community_id: 0,
          is_isolated: false,
        },
        {
          member_key: m2,
          in_degree: 1,
          out_degree: 1,
          weighted_in_degree: 2,
          weighted_out_degree: 2,
          pagerank: 0.5,
          betweenness: 0,
          closeness: 1,
          clustering: 0,
          community_id: 0,
          is_isolated: false,
        },
      ],
      communities: [],
      bridge_members: [],
      view_edges: [{ source: m1, target: m2, weight: 2, directed: true }],
      total_layer_edges: 1,
      members: {
        [m1]: {
          member_key: m1,
          display_name: n1,
          is_bot_candidate: false,
          is_bot_confirmed: false,
          hide_in_share: false,
        },
        [m2]: {
          member_key: m2,
          display_name: n2,
          is_bot_candidate: false,
          is_bot_confirmed: false,
          hide_in_share: false,
        },
      },
    });

    vi.spyOn(api, "getNetwork").mockImplementation(async (dsId) =>
      dsId === "ds_a"
        ? makeNet("ds_a", "uid:a1", "uid:a2", "甲A", "乙A")
        : makeNet("ds_b", "uid:b1", "uid:b2", "甲B", "乙B"),
    );
    vi.spyOn(api, "getNetworkEvolution").mockImplementation(async (dsId) => ({
      dataset_id: dsId,
      availability: "INSUFFICIENT_SAMPLE",
      granularity: "monthly",
      scope: "all",
      periods: [],
      core_trajectories: [],
      pair_trajectories: [],
      members: {},
    }));

    vi.spyOn(api, "getPairComparison").mockImplementation(async (dsId, m1, m2) => ({
      dataset_id: dsId,
      scope: "all",
      member_a: m1,
      member_b: m2,
      total_interactions: 2,
      a_to_b: { total: 1, at: 1, reply: 0, both: 0 },
      b_to_a: { total: 1, at: 0, reply: 1, both: 0 },
      reciprocity_balance: 1.0,
      direction_diff: 0,
      latency_a_replies_b: { count: 0, median_ms: null },
      latency_b_replies_a: { count: 1, median_ms: 1000 },
      shared_topics: [],
      representative_messages: [
        {
          msg_id: dsId === "ds_a" ? "ma1" : "mb1",
          ts_ms: 1000,
          seq_raw: "1",
          member_key: m1,
          sender_display_name: dsId === "ds_a" ? "甲A" : "甲B",
          rendered_text: dsId === "ds_a" ? "A_ONLY_MSG" : "B_ONLY_MSG",
          clean_text: dsId === "ds_a" ? "A_ONLY_MSG" : "B_ONLY_MSG",
          is_valid: true,
          is_system: false,
          is_recalled: false,
        },
      ],
      members: {},
    }));

    const wrapper = mount(NetworkEvolutionView);
    await flushPromises();
    await wrapper.findAll(".subnav button")[2].trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("A_ONLY_MSG");

    store.activeDatasetId = "ds_b";
    await flushPromises();
    expect(wrapper.text()).not.toContain("A_ONLY_MSG");
    expect(wrapper.text()).toContain("B_ONLY_MSG");
  });
});
