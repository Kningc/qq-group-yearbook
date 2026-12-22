import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AiReviewDesk from "../features/ai/AiReviewDesk.vue";
import AiSettingsPanel from "../features/ai/AiSettingsPanel.vue";
import AiWorkbenchView from "../features/ai/AiWorkbenchView.vue";
import DeleteGroupDialog from "../features/imports/DeleteGroupDialog.vue";
import StudioAiPanel from "../features/studio/StudioAiPanel.vue";
import AiPreviewDialog from "../shared/ai/AiPreviewDialog.vue";
import AiReadButton from "../shared/ai/AiReadButton.vue";
import {
  api,
  type AiArtifactDto,
  type AiBatchDto,
  type AiConfigResponse,
  type AiJobResponse,
  type AiSectionDto,
  type RecapPlanDto,
} from "../shared/api/client";
import { useWorkbenchStore } from "../stores/workbench";

const SLOTS = ["microcopy", "map", "reduce", "ondemand", "vlm"] as const;

function config(over: Partial<AiConfigResponse> = {}): AiConfigResponse {
  return {
    enabled: true,
    max_budget_tokens: 60000,
    default_confirm_mode: "strict",
    slots: SLOTS.map((slot) => ({
      slot,
      configured: true,
      base_url: "https://llm.example/v1",
      model: "m",
      timeout_s: 60,
      concurrency: 2,
      max_input_tokens: 8000,
      max_output_tokens: 2000,
      temperature: 0.6,
      json_mode: true,
      token_param: "max_tokens",
      input_price: 0,
      output_price: 0,
      has_api_key: true,
      key_mask: "••••cdef",
    })),
    ...over,
  };
}

function batch(over: Partial<AiBatchDto> = {}): AiBatchDto {
  return {
    batch_id: "b1",
    phase: "map",
    seq: 1,
    label: "2026-01",
    status: "awaiting",
    confirmed: false,
    preview_hash: "h1",
    image_hash: null,
    model: "m",
    base_url: "https://llm.example/v1",
    est_input_tokens: 1000,
    max_output_tokens: 500,
    est_cost: 0,
    used_tokens: 0,
    attempts: 0,
    error_code: null,
    coverage: { read_messages: 40, total_messages: 400, coverage_ratio: 0.1 },
    ...over,
  };
}

function job(over: Partial<AiJobResponse> = {}): AiJobResponse {
  return {
    job_id: "j1",
    dataset_id: "ds1",
    mode: "mapreduce",
    label: "深度叙事",
    status: "PENDING",
    progress: 0,
    error_detail: null,
    confirm_mode: "strict",
    preauth_hash: null,
    preauth_confirmed: false,
    grant: [],
    awaiting_phase: "map",
    max_budget_tokens: 60000,
    spent_tokens: 0,
    coverage: { read_messages: 80, total_messages: 400, coverage_ratio: 0.2 },
    artifact_id: null,
    created_at_ms: 1_767_225_600_000,
    batches: [batch(), batch({ batch_id: "b2", label: "2026-02", preview_hash: "h2", seq: 2 })],
    ...over,
  };
}

function section(over: Partial<AiSectionDto> = {}): AiSectionDto {
  const text = over.text ?? "{{member:uid:a}}起了头。";
  return {
    section_id: "s1",
    kind: "stage",
    slot: "narrative",
    title: "开篇",
    text,
    evidence_tier: "ai_interpretation",
    evidence_ids: ["msg_1", "msg_2"],
    evidence_labels: ["2026-01-11 12:00", "2026-01-11 12:01"],
    quotes: [],
    lines: [],
    subject_member_key: null,
    status: "passed",
    requires_human_review: false,
    review: "pending",
    publishable: true,
    issues: [],
    edited: false,
    display: { title: "开篇", text: "爱丽丝起了头。", subject: null, quotes: [], lines: [] },
    ...over,
  };
}

function artifact(sections: AiSectionDto[], over: Partial<AiArtifactDto> = {}): AiArtifactDto {
  return {
    artifact_id: "a1",
    lineage_id: "a1",
    version: 1,
    is_latest: true,
    dataset_id: "ds1",
    job_id: "j1",
    mode: "mapreduce",
    label: "深度叙事",
    origin: "generated",
    in_scope: true,
    captions_stale: false,
    needs_regeneration: false,
    coverage: { read_messages: 80, total_messages: 400, coverage_ratio: 0.2 },
    stats: {},
    sections,
    created_at_ms: 1,
    ...over,
  };
}

const detailOf = (a: AiArtifactDto) => ({
  artifact: a,
  versions: [{ artifact_id: a.artifact_id, version: a.version, origin: a.origin, created_at_ms: 1 }],
});
const requestDetail = (b: AiBatchDto) => ({
  batch: b,
  request_body: {
    messages: [
      { role: "system", content: "写作要求正文" },
      { role: "user", content: `[m0001 01-11 12:00] P01：${b.label} 的对话` },
    ],
  },
  images: [],
});
const button = (w: VueWrapper, text: string) => {
  const found = w.findAll("button").find((b) => b.text().includes(text));
  if (!found) throw new Error(`no button: ${text}`);
  return found;
};

describe("M5 AI workbench", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeGroupId = "g1";
    store.activeDatasetId = "ds1";
  });

  it("explains that AI is off and offers no way to generate until it is switched on", async () => {
    vi.spyOn(api, "getAiConfig").mockResolvedValue(config({ enabled: false }));
    vi.spyOn(api, "listAiJobs").mockResolvedValue([]);
    vi.spyOn(api, "listAiArtifacts").mockResolvedValue([]);
    const preview = vi.spyOn(api, "previewAi");
    const w = mount(AiWorkbenchView);
    await flushPromises();
    expect(w.find('[data-testid="ai-off"]').text()).toContain("都不需要 AI");
    expect(w.text()).not.toContain("预览要发送的内容");
    await button(w, "去设置").trigger("click");
    await flushPromises();
    const toggle = w.find<HTMLInputElement>('[data-testid="ai-switch"]');
    expect(toggle.element.checked).toBe(false);
    expect(preview).not.toHaveBeenCalled();
    w.unmount();
  });

  it("never shows a stored key and sends a new one only when it is typed", async () => {
    vi.spyOn(api, "getAiConfig").mockResolvedValue(config());
    const patch = vi.spyOn(api, "patchAiSlot").mockResolvedValue(config().slots[0]);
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
    vi.spyOn(api, "patchAiConfig").mockResolvedValue(config());
    const url = w.find<HTMLInputElement>('input[type="url"]');
    await url.setValue("https://typing.example/v1");
    await w.find('[data-testid="ai-switch"]').trigger("change");
    await flushPromises();
    expect(url.element.value).toBe("https://typing.example/v1");
  });

  it("sends only batches whose content was opened and ticked, then asks again for reduce", async () => {
    const first = job();
    const read = vi
      .spyOn(api, "getAiBatch")
      .mockImplementation(async (_j, id) =>
        requestDetail(
          id === "b3"
            ? batch({ batch_id: "b3", phase: "reduce", label: "汇总" })
            : first.batches.find((b) => b.batch_id === id)!,
        ),
      );
    const paused = job({
      status: "PAUSED",
      awaiting_phase: "reduce",
      batches: [
        ...first.batches.map((b) => ({ ...b, status: "succeeded" as const })),
        batch({ batch_id: "b3", phase: "reduce", label: "汇总", preview_hash: "h3" }),
      ],
    });
    const run = vi.spyOn(api, "runAi").mockResolvedValue(paused);
    const w = mount(AiPreviewDialog, { props: { initial: first, groupId: "g1" } });
    await flushPromises();
    expect(read).toHaveBeenCalledWith("j1", "b1");
    expect(w.text()).toContain("P01：2026-01 的对话");
    expect(w.text()).toContain("阅读 80 / 400 条有效发言（20%）");
    const ticks = w.findAll<HTMLInputElement>('input[type="checkbox"]');
    expect(ticks.map((t) => t.element.disabled)).toEqual([false, true]);
    expect(button(w, "发送所选").attributes("disabled")).toBeDefined();
    await ticks[0].setValue(true);
    await button(w, "发送所选 1 批").trigger("click");
    await flushPromises();
    expect(run).toHaveBeenCalledWith("ds1", {
      job_id: "j1",
      confirmations: [{ batch_id: "b1", preview_hash: "h1", image_hash: null }],
      preauth_hash: null,
    });
    // The second phase shows new content with nothing ticked.
    expect(w.text()).toContain("需要重新确认");
    expect(w.text()).toContain("P01：汇总 的对话");
    expect(w.findAll<HTMLInputElement>('input[type="checkbox"]').every((t) => !t.element.checked)).toBe(true);
    expect(w.emitted("finished")).toBeUndefined();
  });

  const grantJob = (over: Partial<AiJobResponse> = {}) =>
    job({
      confirm_mode: "preauthorized",
      preauth_hash: "grant",
      grant: [
        { phase: "map", base_url: "https://map.example/v1", model: "map-stub" },
        { phase: "reduce", base_url: "https://reduce.example/v1", model: "reduce-stub" },
      ],
      ...over,
    });

  it("names both destinations before one click authorizes them", async () => {
    const grant = grantJob();
    vi.spyOn(api, "getAiBatch").mockResolvedValue(requestDetail(grant.batches[0]));
    const done = grantJob({ status: "SUCCEEDED", awaiting_phase: null, artifact_id: "a1" });
    const run = vi.spyOn(api, "runAi").mockResolvedValue(done);
    const w = mount(AiPreviewDialog, { props: { initial: grant, groupId: "g1" } });
    await flushPromises();
    const steps = w.findAll('[data-testid="grant-steps"] li').map((li) => li.text());
    expect(steps).toHaveLength(2);
    expect(steps[0]).toContain("https://map.example/v1");
    expect(steps[0]).toContain("map-stub");
    expect(steps[1]).toContain("https://reduce.example/v1");
    expect(steps[1]).toContain("reduce-stub");
    expect(steps[1]).toContain("发送前不再展示");
    expect(w.text()).toContain("两步合计上限60,000 token");
    expect(w.text()).not.toContain("同一模型");
    const ticks = w.findAll('input[type="checkbox"]');
    expect(ticks).toHaveLength(1);
    await ticks[0].setValue(true);
    await button(w, "授权并发送").trigger("click");
    await flushPromises();
    expect(run.mock.calls[0][1]).toEqual({ job_id: "j1", confirmations: [], preauth_hash: "grant" });
    expect(w.emitted("finished")).toHaveLength(1);
  });

  it("refuses a one-click grant when any destination is unknown", async () => {
    for (const grant of [[], grantJob().grant.slice(0, 1), [grantJob().grant[0], { phase: "reduce", base_url: "", model: "x" }]]) {
      const partial = grantJob({ grant });
      vi.spyOn(api, "getAiBatch").mockResolvedValue(requestDetail(partial.batches[0]));
      const w = mount(AiPreviewDialog, { props: { initial: partial, groupId: "g1" } });
      await flushPromises();
      expect(w.text()).toContain("不能一次授权");
      expect(w.find<HTMLInputElement>('input[type="checkbox"]').element.disabled).toBe(true);
      expect(button(w, "授权并发送").attributes("disabled")).toBeDefined();
      w.unmount();
    }
  });

  it("does not offer map batches again once reduce is waiting", async () => {
    const left = batch({ batch_id: "old", label: "没有发送的旧批次" });
    const reduce = batch({ batch_id: "b3", phase: "reduce", label: "汇总" });
    vi.spyOn(api, "getAiBatch").mockResolvedValue(requestDetail(reduce));
    const paused = job({ status: "PAUSED", awaiting_phase: "reduce", batches: [left, reduce] });
    const w = mount(AiPreviewDialog, { props: { initial: paused, groupId: "g1" } });
    await flushPromises();
    expect(w.text()).not.toContain("没有发送的旧批次");
    expect(w.findAll('input[type="checkbox"]')).toHaveLength(1);
  });

  it("needs separate ticks for text and images before anything is sent", async () => {
    const b = batch({ phase: "vlm", image_hash: "img", label: "图片第 1 批" });
    const vlm = job({ mode: "vlm", awaiting_phase: "vlm", batches: [b], coverage: {} });
    vi.spyOn(api, "getAiBatch").mockResolvedValue({
      ...requestDetail(b),
      images: [{ md5: "m", asset_hash: "x", data_uri: "data:image/jpeg;base64,AA==" }],
    });
    const run = vi.spyOn(api, "runVlm").mockResolvedValue({ ...vlm, status: "SUCCEEDED" });
    const w = mount(AiPreviewDialog, { props: { initial: vlm, groupId: "g1" } });
    await flushPromises();
    expect(w.find(".thumbs img").attributes("src")).toContain("data:image/jpeg");
    const [textTick, imageTick] = w.findAll('input[type="checkbox"]');
    await textTick.setValue(true);
    expect(button(w, "发送所选 0 批").attributes("disabled")).toBeDefined();
    await imageTick.setValue(true);
    await button(w, "发送所选 1 批").trigger("click");
    await flushPromises();
    expect(run).toHaveBeenCalledWith("g1", {
      job_id: "j1",
      confirmations: [{ batch_id: "b1", preview_hash: "h1", image_hash: "img" }],
      preauth_hash: null,
    });
  });

  it("retries unfinished batches and can continue with the finished ones", async () => {
    const broken = job({
      status: "FAILED",
      awaiting_phase: null,
      batches: [
        batch({ status: "succeeded", confirmed: true }),
        batch({ batch_id: "b2", status: "failed", confirmed: true, error_code: "HTTP_503" }),
      ],
    });
    const retry = vi.spyOn(api, "retryAiJob").mockResolvedValue(broken);
    const go = vi.spyOn(api, "continueAiJob").mockResolvedValue(broken);
    const w = mount(AiPreviewDialog, { props: { initial: broken, groupId: "g1" } });
    expect(w.text()).toContain("已完成的 1 批会保留");
    expect(w.text()).toContain("HTTP 503");
    await button(w, "重试未完成的批次").trigger("click");
    await flushPromises();
    await button(w, "用已完成的部分继续").trigger("click");
    await flushPromises();
    expect(retry).toHaveBeenCalledWith("j1", undefined);
    expect(go).toHaveBeenCalledWith("j1");
  });

  it("separates blocked, unreviewed, and ready copy and re-verifies edits", async () => {
    const list = [
      section(),
      section({
        section_id: "s2",
        kind: "role",
        requires_human_review: true,
        publishable: false,
        issues: [{ code: "REVIEW_PERSON", message: "涉及具体人物", blocking: false }],
      }),
      section({
        section_id: "s3",
        kind: "highlight",
        status: "blocked",
        publishable: false,
        issues: [{ code: "QUOTE_MISMATCH", message: "引语与原文不一致", blocking: true }],
      }),
    ];
    const a = artifact(list);
    vi.spyOn(api, "getAiArtifact").mockResolvedValue(detailOf(a));
    const review = vi.spyOn(api, "reviewAiSection").mockResolvedValue(detailOf(a));
    const verify = vi
      .spyOn(api, "verifyAiArtifact")
      .mockResolvedValue(detailOf({ ...a, artifact_id: "a2", version: 2 }));
    const context = vi.spyOn(useWorkbenchStore(), "openMessageContext").mockResolvedValue();
    const w = mount(AiReviewDesk, { props: { artifacts: [a], selectedId: "a1" } });
    await flushPromises();
    expect(w.text()).toContain("3 段中有 1 段可以放进报告");
    expect(w.text()).toContain("爱丽丝起了头");

    await button(w, "2026-01-11 12:01").trigger("click");
    expect(context).toHaveBeenCalledWith("msg_2", "AI 文案的证据");

    const blocked = w.find('[data-status="blocked"]');
    expect(blocked.text()).toContain("引语与原文不一致");
    expect(blocked.findAll("button").some((b) => b.text() === "批准")).toBe(false);

    await button(w, "批准").trigger("click");
    await flushPromises();
    expect(review).toHaveBeenCalledWith("a1", "s2", "approved");

    await blocked.findAll("button").find((b) => b.text() === "编辑")!.trigger("click");
    await w.find("form textarea").setValue("改好了。");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(verify.mock.calls[0][1][0]).toMatchObject({
      section_id: "s3",
      text: "改好了。",
      evidence_ids: ["msg_1", "msg_2"],
    });
    expect(w.emitted("select")?.at(-1)).toEqual(["a2"]);

    await button(w, "待处理").trigger("click");
    expect(w.findAll("article")).toHaveLength(2);
  });

  it("offers no action on copy whose evidence cannot be trusted", async () => {
    const old = artifact([section({ publishable: false })], { needs_regeneration: true });
    vi.spyOn(api, "getAiArtifact").mockResolvedValue(detailOf(old));
    const w = mount(AiReviewDesk, { props: { artifacts: [old], selectedId: "a1" } });
    await flushPromises();
    expect(w.text()).toContain("请到“生成”里重新生成整份");
    expect(w.findAll("article button").every((b) => b.classes("link"))).toBe(true);
  });

  it("keeps placeholders, colons, and line breaks when lines or quotes are edited", async () => {
    const lines = [
      { speaker: "{{member:uid:a}}", text: "听着：第一行\n第二行 | 完" },
      { speaker: "旁白", text: "灯灭了。" },
    ];
    const quotes = [{ msg_id: "msg_1", text: "原话：一\n二 | 三", time_label: "" }];
    const a = artifact([
      section({ kind: "theatre", evidence_ids: [], lines }),
      section({ section_id: "s2", kind: "highlight", quotes }),
    ]);
    vi.spyOn(api, "getAiArtifact").mockResolvedValue(detailOf(a));
    const verify = vi.spyOn(api, "verifyAiArtifact").mockResolvedValue(detailOf(a));
    const w = mount(AiReviewDesk, { props: { artifacts: [a], selectedId: "a1" } });
    await flushPromises();
    const edit = async (kind: string) =>
      w.find(`[data-kind="${kind}"] article`).findAll("button").find((b) => b.text() === "编辑")!.trigger("click");

    await edit("theatre");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(verify.mock.calls[0][1][0].lines).toEqual(lines);

    await edit("theatre");
    await w.find('button[aria-label="删除第 2 句"]').trigger("click");
    await button(w, "添加一句").trigger("click");
    await w.findAll("form .pair input")[1].setValue("旁白");
    await w.findAll("form .pair textarea")[1].setValue("天亮了：真的。");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(verify.mock.calls[1][1][0].lines).toEqual([
      lines[0],
      { speaker: "旁白", text: "天亮了：真的。" },
    ]);

    await edit("highlight");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(verify.mock.calls[2][1][0].quotes).toEqual([{ msg_id: "msg_1", text: quotes[0].text }]);
  });

  it("drops an on-demand reading as soon as the selection changes", async () => {
    let resolve: (j: AiJobResponse) => void = () => undefined;
    const preview = vi
      .spyOn(api, "previewAi")
      .mockReturnValueOnce(new Promise((r) => (resolve = r)))
      .mockRejectedValueOnce(new Error("AI 功能未开启，请先在“AI 叙事”里开启"));
    const w = mount(AiReadButton, { props: { request: { target: "event", event_id: "e1" } } });
    await w.find("button").trigger("click");
    await w.setProps({ request: { target: "event", event_id: "e2" } });
    resolve(job({ mode: "ondemand" }));
    await flushPromises();
    expect(w.findComponent(AiPreviewDialog).exists()).toBe(false);
    await w.find("button").trigger("click");
    await flushPromises();
    expect(preview.mock.calls[1][1]).toEqual({ mode: "ondemand", target: "event", event_id: "e2" });
    await button(w, "去设置").trigger("click");
    expect(useWorkbenchStore().activeTab).toBe("ai");
  });

  it("attaches verified copy to a draft, reports what was left out, and toggles columns", async () => {
    const ready = artifact([section()]);
    const reading = artifact([section()], { artifact_id: "a9", mode: "ondemand" });
    const old = artifact([section()], { artifact_id: "a8", in_scope: false });
    vi.spyOn(api, "listAiArtifacts").mockResolvedValue([ready, reading, old]);
    const plan = {
      plan_id: "p1",
      dataset_id: "ds1",
      status: "editing",
      ai_content: {
        sections: [
          {
            section_id: "s1",
            lineage_id: "a1",
            artifact_id: "a1",
            artifact_version: 1,
            kind: "stage",
            slot: "narrative",
            title: "",
          },
        ],
        show_interpretation: true,
        show_awards: true,
        show_theatre: true,
      },
    } as unknown as RecapPlanDto;
    const attach = vi.spyOn(api, "attachPlanAi").mockResolvedValue({
      plan,
      attached: 1,
      skipped: [{ section_id: "s2", reason: "等待人工复核" }],
    });
    const patch = vi.spyOn(api, "patchPlanAi").mockResolvedValue(plan);
    const ensureSaved = vi.fn().mockResolvedValue("saved");
    const w = mount(StudioAiPanel, { props: { plan, ensureSaved } });
    await flushPromises();
    expect(w.findAll("option")).toHaveLength(1);
    await button(w, "放入报告").trigger("click");
    await flushPromises();
    expect(ensureSaved).toHaveBeenCalled();
    expect(attach).toHaveBeenCalledWith("p1", "a1");
    expect(w.text()).toContain("1 段未通过核验或待复核");
    await w.findAll('input[type="checkbox"]')[2].setValue(false);
    await flushPromises();
    expect(patch).toHaveBeenCalledWith("p1", { show_theatre: false });

    ensureSaved.mockResolvedValue("failed");
    await button(w, "移出全部").trigger("click");
    await flushPromises();
    expect(patch).toHaveBeenCalledTimes(1);

    await w.setProps({ plan: { ...plan, status: "frozen" } as RecapPlanDto });
    expect(w.text()).not.toContain("放入报告");
    expect(w.find<HTMLInputElement>('input[type="checkbox"]').element.disabled).toBe(true);
  });

  it("deletes a group only after typing its name and accepting the loss of frozen reports", async () => {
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
