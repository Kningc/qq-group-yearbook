import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  allOff,
  blockStatus,
  selectedCandidates,
  withBlock,
  withPersonalCard,
  withPersonalPicks,
} from "../features/studio/blockConfig";
import StudioView from "../features/studio/StudioView.vue";
import {
  api,
  type BlockChoicesDto,
  type PlanChoicesResponse,
  type RecapPlanDto,
  type RecapPlanUpdateRequest,
  type StudioPreviewResponse,
} from "../shared/api/client";
import { useWorkbenchStore } from "../stores/workbench";
import { button, choose } from "./helpers";

const words: BlockChoicesDto = {
  id: "words",
  label: "提到最多的词",
  kind: "pick",
  shown: 2,
  candidates: ["甲", "乙", "丙", "丁"].map((label, i) => ({ key: label, label, count: 9 - i })),
};
const lead: BlockChoicesDto = { id: "lead", label: "开头那句话", kind: "switch", shown: 0 };
const speakers: BlockChoicesDto = {
  id: "speakers",
  label: "说话最多的群友",
  kind: "top",
  shown: 2,
  candidates: [1, 2, 3].map((n) => ({ key: `m${n}`, label: `成员${n}`, count: 10 - n })),
};

const PLAN: RecapPlanDto = {
  plan_id: "p1",
  group_id: "g1",
  dataset_id: "d1",
  title: "测试报告",
  subtitle: "",
  epilogue: "",
  period_mode: "stage",
  theme_id: "yearbook",
  status: "editing",
  modules: [
    { id: "topics-words", title: "大家在聊什么", enabled: true, blocks: {} },
    { id: "group-overview", title: "我们聊了多少", enabled: true, blocks: {} },
  ],
  personal: { cards: {}, picks: {}, show_contents: true },
  show_contents: true,
  pinned_ids: [],
  privacy_options: { anonymous_mode: false, enable_personal_views: true, interaction_scope: "all" },
  version_pins: {
    dataset_scope_hash: "h",
    import_ids: [],
    algorithm_version: "5.2.0",
    lexicon_version: 1,
    bot_roster_version: 1,
    timezone: "Asia/Shanghai",
    filter_preset: {},
    ai_artifact_version: "none",
    theme_plan_version: "yearbook@v1",
  },
  source_imports_removed: false,
  plan_version: 1,
  created_at_ms: 1,
  updated_at_ms: 1,
};

function preview(plan: RecapPlanDto, text = "保存过的样子"): StudioPreviewResponse {
  return {
    plan,
    bundle: {
      schemaVersion: "2.0.0",
      themeId: "yearbook",
      groupTitle: plan.title,
      periodLabel: "一段时间",
      periodMode: "stage",
      periodBadge: "阶段回顾",
      status: plan.status,
      frozen: false,
      sourceImportsRemoved: false,
      cards: [
        { id: "topics-words", title: "大家在聊什么", availability: "OK", evidenceTier: "recorded_fact", summaryText: text },
      ],
      personalBundles: ["p01", "p02"].map((personId, i) => ({
        personId,
        displayName: `成员${i + 1}`,
        rank: 1,
        validMessageCount: 5,
        epilogue: "",
        cards: [],
      })),
    },
    member_options: ["p01", "p02"].map((person_id, i) => ({
      member_key: `m${i + 1}`,
      person_id,
      display_name: `成员${i + 1}`,
      valid_message_count: 5,
    })),
  };
}

const GROUP_CHOICES: PlanChoicesResponse = {
  cards: [
    { card_id: "topics-words", title: "大家在聊什么", blocks: [lead, words] },
    { card_id: "group-overview", title: "我们聊了多少", blocks: [lead, speakers] },
  ],
};
const PERSONAL_CHOICES: PlanChoicesResponse = {
  cards: [{ card_id: "personal-vocab", title: "常挂在嘴边的词", blocks: [lead, words] }],
};

async function open(choices: Partial<PlanChoicesResponse> = {}) {
  const store = useWorkbenchStore();
  store.activeGroupId = "g1";
  store.activeDatasetId = "d1";
  vi.spyOn(api, "listThemes").mockResolvedValue([]);
  vi.spyOn(api, "listGroupPlans").mockResolvedValue([PLAN]);
  vi.spyOn(api, "listPins").mockResolvedValue([]);
  vi.spyOn(api, "getPlanPreview").mockResolvedValue(preview(PLAN));
  vi.spyOn(api, "getPlanChoices").mockImplementation(async (_plan, member) => ({
    ...(member ? PERSONAL_CHOICES : GROUP_CHOICES),
    ...choices,
  }));
  const live = vi.spyOn(api, "previewPlanChanges").mockResolvedValue(preview(PLAN, "改过的样子"));
  const save = vi.spyOn(api, "updatePlan").mockResolvedValue(PLAN);
  const wrapper = mount(StudioView);
  await flushPromises();
  return { wrapper, live, save };
}
const last = (live: { mock: { calls: unknown[][] } }) => live.mock.calls.at(-1)![1] as RecapPlanUpdateRequest;
async function settle(): Promise<void> {
  await new Promise((done) => setTimeout(done, 400));
  await flushPromises();
}
const texts = (w: VueWrapper, zone: string) =>
  w.findAll(`[data-testid="${zone}"] button > span`).map((b) => b.text());

describe("block settings", () => {
  it("keeps nothing for a setting that equals the default", () => {
    const off = withBlock({}, "words", { enabled: false });
    expect(off).toEqual({ words: { enabled: false, picks: null, limit: null } });
    expect(withBlock(off, "words", { enabled: true })).toEqual({});
    const mine = withPersonalPicks({}, "m1", "personal-vocab/words", []);
    expect(mine.picks).toEqual({ m1: { "personal-vocab/words": [] } });
    expect(withPersonalPicks(mine, "m1", "personal-vocab/words", null).picks).toEqual({});
    const card = withPersonalCard(mine, "personal-vocab", { enabled: false });
    expect(card).toEqual({ cards: { "personal-vocab": { enabled: false, blocks: {} } }, picks: mine.picks });
    expect(withPersonalCard(card, "personal-vocab", { enabled: true })).toEqual({ cards: {}, picks: mine.picks });
  });

  it("follows the ranking by default and tells an empty choice from no choice", () => {
    expect(selectedCandidates(words, null).map((c) => c.key)).toEqual(["甲", "乙"]);
    expect(selectedCandidates(words, ["丁", "乙", "没有"]).map((c) => c.key)).toEqual(["乙", "丁"]);
    expect(blockStatus(words, undefined)).toBe("自动，前 2 个");
    expect(blockStatus(words, { picks: [] })).toBe("一个都不放");
    expect(blockStatus({ ...words, candidates: [] }, undefined)).toBe("没有内容");
    expect(allOff([lead, words], { lead: { enabled: false } })).toBe(false);
    expect(allOff([lead, words], { lead: { enabled: false }, words: { enabled: false } })).toBe(true);
  });
});

describe("studio block editing", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.spyOn(api, "listAiArtifacts").mockResolvedValue([]);
  });

  it("switches one part off and previews it before anything is saved", async () => {
    const { wrapper, live, save } = await open();
    await button(wrapper, "大家在聊什么").trigger("click");
    await wrapper.get('input[aria-label="显示“开头那句话”"]').trigger("change");
    await settle();
    expect(live).toHaveBeenCalledTimes(1);
    expect(last(live).modules![0].blocks).toEqual({ lead: { enabled: false, picks: null, limit: null } });
    expect(wrapper.text()).toContain("改过的样子");
    expect(wrapper.text()).toContain("还没保存");
    expect(save).not.toHaveBeenCalled();

    // Undoing the change leaves nothing to save.
    await wrapper.get('input[aria-label="显示“开头那句话”"]').trigger("change");
    await settle();
    expect(wrapper.text()).not.toContain("有改动没保存");
  });

  it("chooses words up to the limit, empties the choice, and returns to the ranking", async () => {
    const { wrapper, live, save } = await open();
    await button(wrapper, "大家在聊什么").trigger("click");
    await button(wrapper, "提到最多的词").trigger("click");
    expect(texts(wrapper, "selected")).toEqual(["甲", "乙"]);
    expect(texts(wrapper, "candidates")).toEqual(["甲", "乙", "丙", "丁"]);

    const candidate = (label: string) =>
      wrapper.findAll('[data-testid="candidates"] button').find((b) => b.text().includes(label))!;
    await candidate("丁").trigger("click");
    expect(wrapper.text()).toContain("已经满 2 个");
    await candidate("甲").trigger("click");
    await candidate("丁").trigger("click");
    expect(texts(wrapper, "selected")).toEqual(["乙", "丁"]);
    await settle();
    expect(last(live).modules![0].blocks!.words.picks).toEqual(["乙", "丁"]);

    await button(wrapper, "保存").trigger("click");
    await flushPromises();
    expect((save.mock.calls[0][2].modules ?? [])[0].blocks!.words.picks).toEqual(["乙", "丁"]);
  });

  it("offers clearing and going back to automatic", async () => {
    const { wrapper } = await open();
    await button(wrapper, "大家在聊什么").trigger("click");
    await button(wrapper, "提到最多的词").trigger("click");
    await button(wrapper, "清空").trigger("click");
    expect(wrapper.text()).toContain("一个都不放");
    expect(wrapper.find('[data-testid="selected"]').exists()).toBe(false);
    await button(wrapper, "恢复自动").trigger("click");
    expect(texts(wrapper, "selected")).toEqual(["甲", "乙"]);
    await button(wrapper, "返回").trigger("click");
    expect(wrapper.text()).toContain("自动，前 2 个");
  });

  it("keeps a member's choices to that member and the switches for everyone", async () => {
    const { wrapper, live } = await open();
    await choose(wrapper, "个人");
    await flushPromises();
    expect(wrapper.text()).toContain("只影响成员1");
    await wrapper.get('input[aria-label="显示“常挂在嘴边的词”"]').trigger("change");
    await button(wrapper, "常挂在嘴边的词").trigger("click");
    await button(wrapper, "提到最多的词").trigger("click");
    await button(wrapper, "清空").trigger("click");
    await settle();
    expect(last(live).personal).toEqual({
      cards: { "personal-vocab": { enabled: false, blocks: {} } },
      picks: { m1: { "personal-vocab/words": [] } },
      show_contents: true,
    });
  });

  it("says that a chapter opens and has a switch for each table of contents", async () => {
    const { wrapper, live } = await open();
    const row = button(wrapper, "大家在聊什么");
    expect(row.text()).toContain("展开");
    await row.trigger("click");
    expect(row.text()).toContain("收起");
    await wrapper.get('input[aria-label="显示“目录”"]').trigger("change");
    await choose(wrapper, "个人");
    await flushPromises();
    await wrapper.get('input[aria-label="显示“目录”"]').trigger("change");
    await settle();
    expect(last(live).show_contents).toBe(false);
    expect(last(live).personal!.show_contents).toBe(false);
  });

  it("offers newer statistics when a draft was made from older ones", async () => {
    const { wrapper } = await open({ outdated: true });
    const sync = vi.spyOn(api, "syncPlan").mockResolvedValue(PLAN);
    await button(wrapper, "换成最新的统计").trigger("click");
    await flushPromises();
    expect(sync).toHaveBeenCalledWith("d1", "p1");
  });
});
