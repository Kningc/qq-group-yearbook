import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { describe, expect, it, vi } from "vitest";
import AiSettingsPanel from "../features/ai/AiSettingsPanel.vue";
import AiUsagePanel from "../features/ai/AiUsagePanel.vue";
import { BUDGET, NUMBER_FIELDS } from "../features/ai/slotFields";
import DeleteGroupDialog from "../features/imports/DeleteGroupDialog.vue";
import BlockPicker from "../features/studio/BlockPicker.vue";
import PersonalAiPanel from "../features/studio/PersonalAiPanel.vue";
import StudioAiPanel from "../features/studio/StudioAiPanel.vue";
import openapi from "../generated/openapi.json";
import AiDock from "../shared/ai/AiDock.vue";
import AiNoteCard from "../shared/ai/AiNoteCard.vue";
import {
  api,
  type AiBatchDto,
  type AiConfigResponse,
  type AiGrantDto,
  type AiJobResponse,
  type AiNoteDto,
  type RecapModuleDto,
  type RecapPlanDto,
} from "../shared/api/client";
import { queryClient } from "../shared/api/queryClient";
import { useAiStore } from "../stores/ai";
import { useWorkbenchStore } from "../stores/workbench";
import { button, page } from "./helpers";
import { router } from "./setup";

function config(over: Partial<AiConfigResponse> = {}): AiConfigResponse {
  return {
    enabled: true,
    max_budget_tokens: 300_000,
    tone: "roast",
    slots: (["ondemand", "vlm"] as const).map((slot) => ({
      slot,
      configured: slot === "ondemand",
      base_url: slot === "ondemand" ? "https://llm.example/v1" : "",
      model: slot === "ondemand" ? "writer" : "",
      timeout_s: 180,
      concurrency: 2,
      max_input_tokens: 16_000,
      max_output_tokens: 8_000,
      temperature: null,
      json_mode: true,
      token_param: "max_tokens",
      has_api_key: true,
      key_mask: "••••cdef",
    })),
    ...over,
  };
}
const grant = (over: Partial<AiGrantDto> = {}): AiGrantDto => ({
  granted: true,
  problem: null,
  image_problem: "授权里不包括发送图片",
  endpoints: [{ slot: "ondemand", base_url: "https://llm.example/v1", model: "writer" }],
  max_tokens: 300_000,
  created_at_ms: 1,
  ...over,
});
const batch = (over: Partial<AiBatchDto> = {}): AiBatchDto => ({
  batch_id: "b1",
  label: "爱丽丝 和 鲍勃",
  target: "a|b",
  status: "succeeded",
  preview_hash: "h1",
  risks: [],
  est_input_tokens: 900,
  used_tokens: 0,
  error_code: null,
  ...over,
});
const job = (over: Partial<AiJobResponse> = {}): AiJobResponse => ({
  job_id: "j1",
  dataset_id: "ds1",
  kind: "pair",
  label: "写 1 对搭档",
  status: "SUCCEEDED",
  progress: 1,
  max_budget_tokens: 300_000,
  spent_tokens: 1_200,
  created_at_ms: 1,
  batches: [batch()],
  ...over,
});
const note = (over: Partial<AiNoteDto> = {}): AiNoteDto => ({
  kind: "pair",
  target_id: "a|b",
  title: "一个敢问一个敢答",
  text: "爱丽丝先起头。\n\n鲍勃负责收拾。",
  quip: "分工明确。",
  quotes: [{ msg_id: "m1", text: "你说呢", sender: "爱丽丝", time_label: "2026-01-02 10:00" }],
  score: null,
  keep: true,
  data: {},
  hidden: false,
  edited: false,
  can_undo: false,
  read_messages: 120,
  updated_at_ms: 1,
  ...over,
});

function setUp(over: { config?: AiConfigResponse; grant?: AiGrantDto; notes?: AiNoteDto[] } = {}) {
  vi.spyOn(api, "getAiConfig").mockResolvedValue(over.config ?? config());
  vi.spyOn(api, "getAiGrant").mockResolvedValue(over.grant ?? grant());
  vi.spyOn(api, "listOpenAiJobs").mockResolvedValue([]);
  const list = vi.spyOn(api, "listAiNotes").mockResolvedValue(over.notes ?? []);
  setActivePinia(createPinia());
  const store = useWorkbenchStore();
  store.activeGroupId = "g1";
  store.activeDatasetId = "ds1";
  return { store, list };
}
const card = () =>
  mount(AiNoteCard, { props: { kind: "pair" as const, target: "a|b", ask: "让 AI 说说这两个人" } });

describe("AI words on a page", () => {
  it("shows a stored text on every visit without asking for anything", async () => {
    const { store } = setUp({ notes: [note()] });
    const context = vi.spyOn(store, "openMessageContext").mockResolvedValue();
    const generate = vi.spyOn(api, "generateAi");
    for (let visit = 0; visit < 2; visit += 1) {
      const w = card();
      await flushPromises();
      expect(w.text()).toContain("一个敢问一个敢答");
      expect(w.findAll(".text")).toHaveLength(2);
      await w.get(".quotes button").trigger("click");
      w.unmount();
    }
    expect(context).toHaveBeenCalledWith("m1", expect.any(String));
    expect(generate).not.toHaveBeenCalled();
  });

  it("writes at once when the group is allowed, and shows the result by itself", async () => {
    const { list } = setUp();
    vi.spyOn(api, "generateAi").mockResolvedValue(job());
    const w = card();
    await flushPromises();
    list.mockResolvedValue([note()]);
    await button(w, "让 AI 说说这两个人").trigger("click");
    await flushPromises();
    expect(api.generateAi).toHaveBeenCalledWith("ds1", { kind: "pair", targets: ["a|b"] });
    expect(w.text()).toContain("分工明确。");
    expect(useAiStore().jobs).toEqual([]);
  });

  it("can be edited, taken back, and switched to the original", async () => {
    setUp({ notes: [note({ can_undo: true })] });
    const change = vi
      .spyOn(api, "changeAiNote")
      .mockImplementation(async (_ds, body) => note({ ...(body.title ? { title: body.title } : {}), hidden: Boolean(body.hidden) }));
    const w = card();
    await flushPromises();
    await button(w, "改一改").trigger("click");
    await flushPromises();
    await page().get('.el-dialog input[maxlength="200"]').setValue("我起的名字");
    await button(page(), "保存").trigger("click");
    await flushPromises();
    expect(change.mock.calls[0][1]).toMatchObject({ kind: "pair", target_id: "a|b", title: "我起的名字" });
    expect(w.text()).toContain("我起的名字");
    await button(w, "不要显示").trigger("click");
    await flushPromises();
    expect(change.mock.lastCall?.[1]).toMatchObject({ hidden: true });
    expect(w.text()).not.toContain("我起的名字");
    expect(w.text()).toContain("显示 AI 写的版本");
  });
});

describe("permission and progress", () => {
  it("asks once with the exact destination, then goes on with what was asked for", async () => {
    setUp({ grant: grant({ granted: false, problem: "这个群还没有授权使用 AI", endpoints: [] }) });
    const generate = vi.spyOn(api, "generateAi").mockResolvedValue(job());
    const give = vi.spyOn(api, "giveAiGrant").mockImplementation(async () => {
      vi.mocked(api.getAiGrant).mockResolvedValue(grant());
      return grant();
    });
    const dock = mount(AiDock);
    const w = card();
    await flushPromises();
    await button(w, "让 AI 说说这两个人").trigger("click");
    await flushPromises();
    expect(generate).not.toHaveBeenCalled();
    const text = dock.get(".el-dialog").text();
    expect(text).toContain("https://llm.example/v1");
    expect(text).toContain("writer");
    expect(text).toContain("300,000 token");
    await button(dock, "同意并开始").trigger("click");
    await flushPromises();
    expect(give).toHaveBeenCalledWith("g1", {
      endpoints: [{ slot: "ondemand", base_url: "https://llm.example/v1", model: "writer" }],
      max_tokens: 300_000,
    });
    expect(generate).toHaveBeenCalledTimes(1);
  });

  it("sends nobody anywhere while AI is off, and leads to the settings", async () => {
    setUp({ config: config({ enabled: false }), grant: grant({ granted: false }) });
    const generate = vi.spyOn(api, "generateAi");
    const dock = mount(AiDock);
    await useAiStore().generate({ kind: "term", targets: [] });
    await flushPromises();
    expect(dock.text()).toContain("AI 功能还没有开启");
    await button(dock, "去设置").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("ai");
    expect(generate).not.toHaveBeenCalled();
  });

  it("shows what was not masked and sends it only on a separate yes", async () => {
    setUp();
    const risky = batch({ status: "awaiting", risks: [{ kind: "contact", where: "m0003", excerpt: "找我 a@b.c" }] });
    vi.spyOn(api, "generateAi").mockResolvedValue(job({ status: "PAUSED", batches: [risky] }));
    const resume = vi.spyOn(api, "resumeAiJob").mockResolvedValue(job());
    const dock = mount(AiDock);
    await useAiStore().generate({ kind: "pair", targets: ["a|b"] });
    await flushPromises();
    expect(dock.get(".el-dialog").text()).toContain("找我 a@b.c");
    expect(resume).not.toHaveBeenCalled();
    await button(dock, "我不介意，发送").trigger("click");
    await flushPromises();
    expect(resume).toHaveBeenCalledWith("j1", [{ batch_id: "b1", preview_hash: "h1" }]);
  });

  it("says why something was not written and lets the rest be tried again", async () => {
    setUp();
    const parts = [batch(), batch({ batch_id: "b2", status: "failed", error_code: "THINKING_USED_OUTPUT" })];
    vi.spyOn(api, "generateAi").mockResolvedValue(job({ status: "FAILED", batches: parts }));
    const resume = vi.spyOn(api, "resumeAiJob").mockResolvedValue(job());
    const w = mount(AiDock);
    await useAiStore().generate({ kind: "moment", targets: ["x", "y"] });
    await flushPromises();
    expect(w.text()).toContain("写好 1 / 2");
    expect(w.text()).toContain("请在 AI 设置里调高输出上限");
    await button(w, "重试没写成的").trigger("click");
    await flushPromises();
    expect(resume).toHaveBeenCalledWith("j1", []);
    expect(w.find(".dock").exists()).toBe(false);
  });

  it("finds runs again after the page was reloaded", async () => {
    setUp();
    vi.mocked(api.listOpenAiJobs).mockResolvedValue([
      job({ status: "RUNNING", batches: [batch({ status: "running" })] }),
    ]);
    const w = mount(AiDock);
    await flushPromises();
    expect(w.text()).toContain("写 1 对搭档");
    expect(useAiStore().isWriting("pair", "a|b")).toBe(true);
    expect(useAiStore().isWriting("pair", "c|d")).toBe(false);
  });
});

describe("AI settings", () => {
  it("states the limits the API has", () => {
    const schemas = openapi.components.schemas as unknown as Record<
      string,
      { properties: Record<string, { anyOf: { minimum?: number; maximum?: number }[] }> }
    >;
    const limits = (schema: string, key: string) => {
      const [{ minimum, maximum }] = schemas[schema].properties[key].anyOf;
      return { min: minimum, max: maximum };
    };
    for (const { key, min, max } of NUMBER_FIELDS) expect(limits("AiSlotPatchRequest", key)).toEqual({ min, max });
    expect(limits("AiSettingsPatchRequest", "max_budget_tokens")).toEqual(BUDGET);
  });

  it("points at a value outside the limits instead of sending it", async () => {
    setUp();
    const patch = vi.spyOn(api, "patchAiSlot").mockResolvedValue(config().slots[0]);
    const w = mount(AiSettingsPanel);
    await flushPromises();
    const output = w.get<HTMLInputElement>('input[aria-label="输出上限"]');
    await output.setValue("100000");
    expect(w.text()).toContain("最多 32000，范围 100 到 32000");
    expect(output.attributes("aria-invalid")).toBe("true");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(patch).not.toHaveBeenCalled();
    expect(w.get(".el-collapse-item").classes()).toContain("is-active");
    await output.setValue("");
    expect(w.text()).toContain("要填一个数字");
    await output.setValue("9000");
    await w.get('input[aria-label="温度"]').setValue("");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(patch.mock.calls[0]).toEqual([
      "ondemand",
      expect.objectContaining({ max_output_tokens: 9000, temperature: null }),
    ]);
  });

  it("names the refused field when the API answers 422", async () => {
    const answer = (detail: unknown) =>
      vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail }), { status: 422 })));
    answer([
      { type: "less_than_equal", loc: ["body", "max_output_tokens"], limits: { le: 32000 } },
      { type: "int_parsing", loc: ["body", "concurrency"], limits: {} },
    ]);
    await expect(api.patchAiSlot("ondemand", {})).rejects.toThrow("输出上限最多 32000；同时写几份要填数字");
    answer([]);
    await expect(api.patchAiSlot("ondemand", {})).rejects.toThrow("HTTP 422");
    vi.unstubAllGlobals();
  });

  it("never shows a stored key and sends a new one only when it is typed", async () => {
    setUp();
    const patch = vi.spyOn(api, "patchAiSlot").mockResolvedValue(config().slots[0]);
    vi.spyOn(api, "patchAiConfig").mockResolvedValue(config());
    const w = mount(AiSettingsPanel);
    await flushPromises();
    const key = w.find<HTMLInputElement>('input[type="password"]');
    expect(key.element.value).toBe("");
    expect(key.attributes("placeholder")).toContain("••••cdef");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(patch.mock.calls[0][1]).not.toHaveProperty("api_key");
    await key.setValue("sk-new");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(patch.mock.calls[1][1]).toMatchObject({ api_key: "sk-new" });
    expect(key.element.value).toBe("");

    // Flipping the switch must not wipe a half-finished form.
    const url = w.find<HTMLInputElement>('input[type="url"]');
    await url.setValue("https://typing.example/v1");
    await w.find('[data-testid="ai-switch"] input').trigger("change");
    await flushPromises();
    expect(url.element.value).toBe("https://typing.example/v1");
  });

  it("lists what was spent, earlier versions included, and takes the permission back", async () => {
    setUp();
    const row = { job_id: "j1", kind: "pair", label: "写 1 对搭档", status: "SUCCEEDED" as const, sent: 1, spent_tokens: 1_200, created_at_ms: 1, current: true };
    vi.spyOn(api, "listAiUsage").mockResolvedValue([
      row,
      { ...row, job_id: "j0", kind: "mapreduce", label: "深度叙事", spent_tokens: 200_000, current: false },
    ]);
    const withdraw = vi.spyOn(api, "withdrawAiGrant").mockResolvedValue(grant({ granted: false }));
    const w = mount(AiUsagePanel);
    await flushPromises();
    expect(w.text()).toContain("201,200 token");
    expect(w.text()).toContain("深度叙事（旧版）");
    await button(w, "收回授权").trigger("click");
    await flushPromises();
    expect(withdraw).toHaveBeenCalledWith("g1");
    expect(w.text()).toContain("还没有授权");
  });
});

describe("AI help with a report", () => {
  const chapter = (id: string): RecapModuleDto =>
    ({ id, title: id, enabled: true, ai_copy: "原来的话", blocks: {} }) as RecapModuleDto;
  const proposal = {
    picks: { "topics-words/words": ["剧本", "接龙"] },
    quips: { "topics-words": "全靠嘴硬。" },
    epilogue: "先散了。",
    awards: [{ member_key: "uid:a", title: "接棒奖", text: "接得住。" }],
    theatre: null,
  };

  it("offers to comment on the words that only have an explanation", async () => {
    const term = (target_id: string, over: Partial<AiNoteDto> = {}) => note({ kind: "term", target_id, title: "", quip: "", ...over });
    setUp({ notes: [term("剧本"), term("接龙", { quip: "接到忘了在接什么。" }), term("时间", { keep: false }), note()] });
    const generate = vi.spyOn(api, "generateAi").mockResolvedValue(job({ kind: "term" }));
    const w = mount(StudioAiPanel, {
      props: {
        plan: { plan_id: "p1", dataset_id: "ds1" } as RecapPlanDto,
        frozen: false,
        ensureSaved: vi.fn(async () => "saved" as const),
        modules: [],
        epilogue: "",
        content: { sections: [], show_page_words: true, show_awards: false, show_theatre: false },
      },
    });
    await flushPromises();
    expect(w.text()).toContain("有 1 个词和梗还没有锐评");
    await button(w, "让 AI 补写").trigger("click");
    await flushPromises();
    expect(generate).toHaveBeenCalledWith("ds1", expect.objectContaining({ kind: "term", targets: ["剧本"] }));
  });

  it("writes the portrait and the letters first, then the page of the member, and takes it back in one click", async () => {
    const person = (key: string, n = 200) => ({ member_key: key, person_id: key, display_name: key, valid_message_count: n, mbti_code: null });
    const page = { picks: { "personal-vocab/words": ["剧本"] }, quips: { "personal-overview": "你又来了。" }, remarks: { 剧本: "说了就当做了" }, epilogue: "人别走。" };
    const { list } = setUp();
    list.mockResolvedValue([note({ kind: "page", target_id: "p1|uid:a", data: page })]);
    const ran = (kind: "member" | "mbti" | "page", target: string) =>
      job({ kind, batches: [{ ...job().batches[0], target, status: "succeeded" }] });
    const generate = vi
      .spyOn(api, "generateAi")
      .mockResolvedValueOnce(ran("member", "uid:a"))
      .mockResolvedValueOnce(ran("mbti", "uid:a"))
      .mockResolvedValueOnce(ran("page", "p1|uid:a"));
    const personal = { cards: {}, picks: { "uid:b": { "personal-vocab/words": ["接龙"] } } };
    const w = mount(PersonalAiPanel, {
      props: {
        plan: { plan_id: "p1", dataset_id: "ds1" } as RecapPlanDto,
        member: person("uid:a"),
        members: [person("uid:a"), person("uid:b"), person("uid:c")],
        frozen: false,
        ensureSaved: vi.fn(async () => "saved" as const),
        personal,
        "onUpdate:personal": (v: object) => w.setProps({ personal: v }),
        content: { sections: [], show_page_words: true, show_awards: true, show_theatre: true },
      },
    });
    await flushPromises();
    expect(w.text()).toContain("还没编的 3 个人都编");
    await button(w, "编uid:a的").trigger("click");
    await flushPromises();
    expect(generate.mock.calls.map((c) => [c[1].kind, c[1].targets])).toEqual([
      ["member", ["uid:a"]],
      ["mbti", ["uid:a"]],
      ["page", ["p1|uid:a"]],
    ]);
    const after = w.props("personal");
    expect(after.picks).toEqual({ ...personal.picks, "uid:a": { "personal-vocab/words": ["剧本"] } });
    expect(after.words?.["uid:a"]).toEqual({ quips: page.quips, remarks: page.remarks, epilogue: "人别走。" });
    expect(w.text()).toContain("编好了 1 个人的个人页");
    expect(w.text()).toContain("还没编的 2 个人都编");

    await button(w, "撤销这次改动").trigger("click");
    expect(w.props("personal")).toEqual(personal);
  });

  it("puts a proposal into the draft and takes all of it back with one click", async () => {
    const { list } = setUp();
    const plan = { plan_id: "p1", dataset_id: "ds1" } as RecapPlanDto;
    vi.spyOn(api, "generateAi").mockResolvedValue(job({ kind: "report" }));
    list.mockResolvedValue([note({ kind: "report", target_id: "p1", data: proposal })]);
    const ensureSaved = vi.fn(async () => "saved" as const);
    const w = mount(StudioAiPanel, {
      props: {
        plan,
        frozen: false,
        ensureSaved,
        modules: [chapter("topics-words"), chapter("time-rhythm")],
        "onUpdate:modules": (v: RecapModuleDto[]) => w.setProps({ modules: v }),
        epilogue: "原来的结语",
        "onUpdate:epilogue": (v: string) => w.setProps({ epilogue: v }),
        content: { sections: [], show_page_words: true, show_awards: false, show_theatre: false },
        "onUpdate:content": (v: object) => w.setProps({ content: v }),
      },
    });
    await button(w, "开始").trigger("click");
    await flushPromises();
    expect(ensureSaved).toHaveBeenCalled();
    expect(api.generateAi).toHaveBeenCalledWith("ds1", expect.objectContaining({ kind: "report", targets: ["p1"], awards: true }));
    const [words, rhythm] = w.props("modules");
    expect(words.blocks?.words?.picks).toEqual(["剧本", "接龙"]);
    expect([words.ai_copy, rhythm.ai_copy]).toEqual(["全靠嘴硬。", "原来的话"]);
    expect(w.props("epilogue")).toBe("先散了。");
    expect(w.props("content").sections).toHaveLength(1);
    expect(w.props("content")).toMatchObject({ show_awards: true, show_theatre: false });
    expect(w.text()).toContain("发了 1 个奖");

    await button(w, "撤销这次改动").trigger("click");
    expect(w.props("modules")[0]).toMatchObject({ ai_copy: "原来的话", blocks: {} });
    expect(w.props("epilogue")).toBe("原来的结语");
    expect(w.props("content").sections).toEqual([]);
  });
});

describe("choosing moments for a report", () => {
  const block = {
    id: "moments",
    label: "热闹时刻",
    kind: "pick" as const,
    shown: 5,
    candidates: [
      { key: "evt_1_2", label: "蟑螂夜袭", count: 80, extra: "1 月 2 日", about: "先有人求救。", md5: null },
      { key: "evt_3_4", label: "聊起舍友、宿舍", count: 50, extra: "1 月 3 日", about: "", md5: null },
    ],
  };

  it("shows the story behind a title and offers to read the others", async () => {
    setUp({ notes: [note({ kind: "moment", target_id: "1_2", score: 4 })] });
    const generate = vi.spyOn(api, "generateAi").mockResolvedValue(job({ kind: "moment" }));
    const refresh = vi.spyOn(queryClient, "invalidateQueries");
    const w = mount(BlockPicker, {
      props: { block, owner: "", frozen: false, readable: true, modelValue: null },
    });
    await flushPromises();
    expect(w.get('[data-testid="candidates"]').text()).toContain("先有人求救。");
    await button(w, "让 AI 整理其余 1 个").trigger("click");
    await flushPromises();
    expect(generate).toHaveBeenCalledWith("ds1", { kind: "moment", targets: ["evt_3_4"] });
    // The list of candidates is read again, so the new title replaces the old one.
    expect(refresh).toHaveBeenCalledWith({ queryKey: ["plan-choices"] });
  });
});

describe("deleting a group", () => {
  it("needs its name typed and the loss of frozen reports accepted", async () => {
    vi.spyOn(api, "listGroupPlans").mockResolvedValue([
      { plan_id: "p", title: "旧年报", status: "frozen" } as RecapPlanDto,
    ]);
    const remove = vi
      .spyOn(api, "deleteGroup")
      .mockResolvedValue({ deleted: true, frozen_reports_deleted: 1 });
    const group = { group_id: "g1", group_name: "合成群" } as never;
    const w = mount(DeleteGroupDialog, { props: { group } });
    await flushPromises();
    const go = button(w, "删除全部数据");
    await w.find('input[type="text"]').setValue("合成群");
    expect(go.attributes("disabled")).toBeDefined();
    await w.find('input[type="checkbox"]').setValue(true);
    await go.trigger("click");
    await flushPromises();
    expect(remove).toHaveBeenCalledWith("g1", true);
    expect(w.emitted("deleted")).toHaveLength(1);
  });
});
