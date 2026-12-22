import { flushPromises, mount } from "@vue/test-utils";
import { ElMessageBox } from "element-plus";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import EventsView from "../features/events/EventsView.vue";
import { api } from "../shared/api/client";
import { useWorkbenchStore } from "../stores/workbench";
import { openTab } from "./helpers";

describe("EventsView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders parallel-topic events with rename/pin, propagation timelines, and highlights", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_1";

    const members = {
      "uid:u1": {
        member_key: "uid:u1",
        display_name: "甲同学",
        is_bot_candidate: false,
        is_bot_confirmed: false,
        hide_in_share: false,
      },
      "uid:u2": {
        member_key: "uid:u2",
        display_name: "乙同学",
        is_bot_candidate: false,
        is_bot_confirmed: false,
        hide_in_share: false,
      },
    };

    vi.spyOn(api, "getEvents").mockResolvedValue({
      dataset_id: "ds_1",
      availability: "OK",
      events: [
        {
          event_id: "evt_1_2",
          title: "热议事件：显卡",
          start_ts_ms: 1767225600000,
          end_ts_ms: 1767226200000,
          message_count: 14,
          unique_speakers: 3,
          peak_z_score: 2.9,
          max_reply_depth: 3,
          parallel_thread_count: 2,
          top_terms: ["显卡", "火锅"],
          threads: [
            {
              thread_id: "thr_1",
              root_msg_id: "m1",
              msg_count: 7,
              participants: ["uid:u1", "uid:u2"],
              top_terms: ["显卡"],
              hard_edge_count: 2,
              soft_edge_count: 3,
            },
          ],
          relay_edges: [],
          uncertain_msg_ids: [],
          core_msg_ids: ["m1"],
          is_user_edited: false,
        },
      ],
      core_messages_by_id: {},
      members,
    });

    const overrideSpy = vi.spyOn(api, "applyEventOverride").mockResolvedValue({
      dataset_id: "ds_1",
      availability: "OK",
      events: [
        {
          event_id: "evt_1_2",
          title: "显卡之夜",
          start_ts_ms: 1767225600000,
          end_ts_ms: 1767226200000,
          message_count: 14,
          unique_speakers: 3,
          peak_z_score: 2.9,
          max_reply_depth: 3,
          parallel_thread_count: 2,
          top_terms: ["显卡"],
          threads: [],
          relay_edges: [],
          uncertain_msg_ids: [],
          core_msg_ids: ["m1"],
          is_user_edited: true,
        },
      ],
      core_messages_by_id: {},
      members,
    });

    vi.spyOn(api, "getTimelines").mockResolvedValue({
      dataset_id: "ds_1",
      disclaimer: "首次观测绝不推断为原创者",
      memes: [
        {
          item_kind: "meme",
          item_key: "神梗起飞",
          label: "神梗起飞",
          total_uses: 12,
          unique_adopters: 3,
          cross_day_recurrence_days: 2,
          first_observed_ts_ms: 1767225600000,
          first_observed_member_key: "uid:u1",
          first_observed_msg_id: "m1",
          first_distinct_follower_member_key: "uid:u2",
          peak_date: "2026-01-01",
          peak_count: 8,
          revived: true,
          daily_points: [
            { date: "2026-01-01", count: 8, unique_users: 2 },
            { date: "2026-01-05", count: 4, unique_users: 3 },
          ],
          propagation_edges: [{ from_member: "uid:u1", to_member: "uid:u2", msg_id: "m2" }],
        },
      ],
      topics: [],
      stickers: [],
      single_user_spam_excluded: { meme: 1, topic: 0, sticker: 0 },
      members,
    });

    vi.spyOn(api, "getHighlightCandidates").mockResolvedValue({
      dataset_id: "ds_1",
      availability: "OK",
      candidates: [
        {
          candidate_id: "hl_1",
          title: "名场面：显卡",
          score: 88.5,
          start_ts_ms: 1767225600000,
          end_ts_ms: 1767226200000,
          message_count: 14,
          unique_users: 3,
          max_reply_depth: 3,
          max_repeat_chain: 4,
          sticker_count: 5,
          trigger_reasons: ["高频爆发（14 条）", "多人复读接龙（4 连）"],
          score_breakdown: {},
          anchor_msg_id: "m1",
          sample_msg_ids: ["m1"],
          participants: ["uid:u1", "uid:u2"],
          is_pinned: false,
        },
      ],
      members,
    });

    vi.spyOn(api, "listPins").mockResolvedValue([]);
    const wrapper = mount(EventsView);
    await flushPromises();

    expect(wrapper.text()).toContain("热议事件：显卡");
    expect(wrapper.text()).toContain("2 个话题");
    expect(wrapper.text()).toContain("甲同学");

    // Rename event
    vi.spyOn(ElMessageBox, "prompt").mockResolvedValue({ value: "显卡之夜", action: "confirm" } as never);
    wrapper.findComponent({ name: "ElDropdown" }).vm.$emit("command", "rename");
    await flushPromises();
    expect(overrideSpy).toHaveBeenCalledWith(
      "ds_1",
      {
        action: "rename",
        target_key: "evt_1_2",
        payload: { title: "显卡之夜" },
      },
      expect.any(Object),
    );
    expect(wrapper.text()).toContain("显卡之夜");

    // Switch to timelines tab
    await openTab(wrapper, "梗的传播");
    await flushPromises();
    expect(wrapper.text()).toContain("神梗起飞");
    expect(wrapper.text()).toContain("首次观测绝不推断为原创者");
    expect(wrapper.text()).toContain("乙同学");
    expect(wrapper.findAll('[data-testid="spread-path"] li')).toHaveLength(1);

    // Switch to highlights tab
    await openTab(wrapper, "名场面候选");
    await flushPromises();
    expect(wrapper.text()).toContain("综合 88.5 分");
    expect(wrapper.text()).toContain("多人复读接龙（4 连）");
  });
});
