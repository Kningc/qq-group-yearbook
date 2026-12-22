import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import RecapStudioView from "../features/studio/RecapStudioView.vue";
import { api, type RecapPlanDto, type StudioPreviewResponse, type ThemeManifestDto } from "../shared/api/client";
import { useWorkbenchStore } from "../stores/workbench";

const mockThemes: ThemeManifestDto[] = [
  {
    id: "yearbook",
    name: "纸质年鉴",
    description: "温润纸质年鉴",
    version: "1.0.0",
    tone: "warm_archival",
    metric_slots: ["group.overview"],
    ai_slots: ["epilogue_letter"],
    group_scenes: ["group-overview"],
    personal_scenes: ["personal-cover"],
    poster_presets: [
      { id: "group-card", name: "群聊经典海报", scope: "group", width: 1080, height: 1440, description: "" },
      { id: "personal-card", name: "个人海报", scope: "personal", width: 1080, height: 1440, description: "" },
    ],
    tokens: {
      bg: "#f6f1e7",
      surface: "#fffdf8",
      surface_alt: "#efe7d8",
      ink: "#1f1b16",
      muted: "#6c6257",
      border: "#dfd5c3",
      accent: "#0f6d63",
      accent_secondary: "#b84a2f",
      accent_soft: "#dff2ee",
      badge_bg: "#f4dfd6",
      badge_text: "#8f341d",
      font_heading: "serif",
      font_body: "sans-serif",
      is_dark: false,
    },
  },
  {
    id: "neon",
    name: "暗黑霓虹",
    description: "深空霓虹",
    version: "1.0.0",
    tone: "nocturnal_synth",
    metric_slots: ["group.overview"],
    ai_slots: ["epilogue_letter"],
    group_scenes: ["group-overview"],
    personal_scenes: ["personal-cover"],
    poster_presets: [
      { id: "group-card", name: "群聊经典海报", scope: "group", width: 1080, height: 1440, description: "" },
    ],
    tokens: {
      bg: "#090e1a",
      surface: "#121a2d",
      surface_alt: "#1a2540",
      ink: "#f1f5f9",
      muted: "#94a3b8",
      border: "#263455",
      accent: "#22d3ee",
      accent_secondary: "#c084fc",
      accent_soft: "#16354a",
      badge_bg: "#331c4d",
      badge_text: "#e9d5ff",
      font_heading: "sans-serif",
      font_body: "sans-serif",
      is_dark: true,
    },
  },
];

function makePlan(status: "editing" | "frozen" = "editing"): RecapPlanDto {
  return {
    plan_id: "plan_m3_01",
    group_id: "grp_1",
    dataset_id: "ds_1",
    snapshot_id: "snap_1",
    title: "星灯社 · 阶段回顾",
    subtitle: "百日纪实",
    epilogue: "感谢同行",
    period_mode: "stage",
    theme_id: "yearbook",
    status,
    modules: [
      {
        id: "group-overview",
        enabled: true,
        title: "核心总览",
        subtitle: "六层计数",
        note: "",
        ai_copy: "",
        availability: "OK",
        auto_omitted: false,
        omit_reason: null,
      },
      {
        id: "annual-comparison",
        enabled: false,
        title: "跨年与年度同比",
        subtitle: "",
        note: "",
        ai_copy: "",
        availability: "NOT_APPLICABLE",
        auto_omitted: true,
        omit_reason: "非完整年度区间，自动省略",
      },
    ],
    pinned_ids: [],
    privacy_options: {
      anonymous_mode: false,
      enable_personal_views: true,
      embed_stickers: true,
      sticker_max_px: 192,
      embed_max_total_bytes: 1_500_000,
      allow_selected_quotes: true,
      interaction_scope: "all",
    },
    version_pins: {
      dataset_scope_hash: "hash1234",
      import_ids: ["imp_1"],
      algorithm_version: "3.0.0",
      lexicon_version: 2,
      bot_roster_version: 1,
      timezone: "Asia/Shanghai",
      filter_preset: { interaction_scope: "all" },
      ai_artifact_version: "none",
      theme_plan_version: "yearbook@v1",
    },
    source_imports_removed: false,
    plan_version: 1,
    created_at_ms: 1700000000000,
    updated_at_ms: 1700000000000,
    frozen_at_ms: status === "frozen" ? 1700000001000 : null,
  };
}

function makePreview(status: "editing" | "frozen" = "editing"): StudioPreviewResponse {
  const plan = makePlan(status);
  return {
    plan,
    bundle: {
      schemaVersion: "2.0.0",
      planId: plan.plan_id,
      themeId: plan.theme_id,
      groupTitle: plan.title,
      subtitle: plan.subtitle,
      epilogue: plan.epilogue,
      periodLabel: "2026-01-01 至 2026-04-10（100 自然日 / 91 活跃日）",
      periodMode: "stage",
      periodBadge: "阶段 / 季度回顾",
      status,
      frozen: status === "frozen",
      sourceImportsRemoved: false,
      versionPins: plan.version_pins as unknown as Record<string, unknown>,
      privacyOptions: plan.privacy_options as unknown as Record<string, unknown>,
      cards: [
        {
          id: "group-overview",
          title: "核心总览",
          availability: "OK",
          evidenceTier: "recorded_fact",
          summaryText: "共沉淀有效发言 20,091 条。",
          kpis: [{ label: "有效发言", value: "20,091" }],
        },
      ],
      personalBundles: [
        {
          personId: "p01",
          displayName: "鲍勃",
          rank: 1,
          validMessageCount: 520,
          activeDays: 60,
          longestStreakDays: 14,
          peakHour: 22,
          nightSharePct: 12.5,
          behaviorCode: "ENTJ",
          periodLabel: "2026-01-01 至 2026-04-10",
          periodBadge: "阶段 / 季度回顾",
          epilogue: "感谢鲍勃。",
          cards: [
            {
              id: "personal-overview",
              title: "个人发言总览",
              availability: "OK",
              evidenceTier: "recorded_fact",
              summaryText: "共发言 520 条。",
            },
          ],
        },
      ],
      pinnedHighlights: [],
      embeddedAssets: {},
      embeddedAssetBytes: 0,
      privacyWarnings: [],
      manualCopyWarnings: ["自定义文案「回顾结语」疑似包含已隐藏成员的名称关键词"],
      aiReviewFlags: [],
      posterSummary: {
        periodBadge: "阶段 / 季度回顾",
        validMessages: 20091,
        speakerCount: 22,
        activeDays: 91,
        spanCalendarDays: 100,
        peakHour: 22,
      },
    },
    member_options: [
      {
        member_key: "uid:u_bob",
        person_id: "p01",
        display_name: "鲍勃",
        valid_message_count: 520,
        behavior_code: "ENTJ",
      },
    ],
  };
}

describe("M3 RecapStudioView", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
    vi.spyOn(api, "listAiArtifacts").mockResolvedValue([]);
  });

  it("loads plan, shows auto-omitted module & privacy warning, switches theme/view, freezes, and opens export wizard", async () => {
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_1";

    const editingPlan = makePlan("editing");
    const frozenPlan = makePlan("frozen");

    vi.spyOn(api, "listThemes").mockResolvedValue(mockThemes);
    vi.spyOn(api, "listGroupPlans").mockResolvedValue([editingPlan]);
    vi.spyOn(api, "listPins").mockResolvedValue([]);
    const previewSpy = vi
      .spyOn(api, "getPlanPreview")
      .mockResolvedValueOnce(makePreview("editing"))
      .mockResolvedValueOnce(makePreview("frozen"));
    const freezeSpy = vi.spyOn(api, "freezePlan").mockResolvedValue(frozenPlan);
    const htmlSpy = vi
      .spyOn(api, "exportPlanHtml")
      .mockResolvedValue({ blob: new Blob(["<html></html>"]), filename: "recap.html" });
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:mock"),
      revokeObjectURL: vi.fn(),
    });

    const wrapper = mount(RecapStudioView);
    await flushPromises();

    // Renders plan, live preview, auto-omitted module badge, and manual copy privacy warning
    expect(wrapper.text()).toContain("星灯社 · 阶段回顾");
    expect(wrapper.text()).toContain("20,091");
    expect(wrapper.text()).toContain("自动省略");
    expect(wrapper.text()).toContain("隐私关键词提醒");

    // Switch to personal perspective in top bar
    const personalBtn = wrapper
      .findAll(".view-switch button")
      .find((b) => b.text().includes("个人视角"));
    expect(personalBtn).toBeDefined();
    await personalBtn!.trigger("click");
    expect(wrapper.text()).toContain("鲍勃 · 个人专属回顾");

    // Freeze plan -> calls freeze API & reloads frozen preview
    const freezeBtn = wrapper.find("button.btn-freeze");
    await freezeBtn.trigger("click");
    await flushPromises();
    expect(freezeSpy).toHaveBeenCalledWith("ds_1", "plan_m3_01");
    expect(previewSpy).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("已冻结报告");

    // Expand 9-pin drawer
    const pinsBtn = wrapper.findAll("button.btn-ghost").find((b) => b.text().includes("9 项指纹"));
    await pinsBtn!.trigger("click");
    expect(wrapper.text()).toContain("hash1234");
    expect(wrapper.text()).toContain("yearbook@v1");

    // Open export wizard and trigger offline HTML export
    const wizBtn = wrapper
      .findAll("button.btn-primary")
      .find((b) => b.text().includes("隐私裁剪与四形态导出"));
    await wizBtn!.trigger("click");
    const htmlBtn = wrapper
      .findAll("button")
      .find((b) => b.text().includes("导出单文件 HTML"));
    await htmlBtn!.trigger("click");
    await flushPromises();
    expect(htmlSpy).toHaveBeenCalledWith("plan_m3_01", "yearbook");
  });

  it("auto-saves dirty edits before export and freeze, and exports frozen network via plan endpoint", async () => {
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_1";

    const editingPlan = makePlan("editing");
    const updatedPlan: RecapPlanDto = {
      ...editingPlan,
      title: "最终标题",
      privacy_options: { ...editingPlan.privacy_options, anonymous_mode: true },
      plan_version: 2,
    };
    const frozenPlan: RecapPlanDto = {
      ...updatedPlan,
      status: "frozen",
      source_imports_removed: true,
      frozen_at_ms: 1700000002000,
    };

    const callOrder: string[] = [];
    vi.spyOn(api, "listThemes").mockResolvedValue(mockThemes);
    vi.spyOn(api, "listGroupPlans").mockResolvedValue([editingPlan]);
    vi.spyOn(api, "listPins").mockResolvedValue([]);
    vi.spyOn(api, "getPlanPreview")
      .mockResolvedValueOnce(makePreview("editing"))
      .mockResolvedValueOnce({ ...makePreview("editing"), plan: updatedPlan })
      .mockResolvedValueOnce({ ...makePreview("editing"), plan: updatedPlan })
      .mockResolvedValueOnce({ ...makePreview("frozen"), plan: frozenPlan });
    const updateSpy = vi.spyOn(api, "updatePlan").mockImplementation(async () => {
      callOrder.push("updatePlan");
      return updatedPlan;
    });
    const htmlSpy = vi.spyOn(api, "exportPlanHtml").mockImplementation(async () => {
      callOrder.push("exportPlanHtml");
      return { blob: new Blob(["<html></html>"]), filename: "recap.html" };
    });
    const freezeSpy = vi.spyOn(api, "freezePlan").mockImplementation(async () => {
      callOrder.push("freezePlan");
      return frozenPlan;
    });
    const planNetSpy = vi.spyOn(api, "getPlanNetwork").mockResolvedValue({
      plan_id: "plan_m3_01",
      status: "frozen",
      scope: "all",
      layer: "merged",
      nodes: [{ member_key: "uid:u_bob", weighted_in_degree: 3, weighted_out_degree: 2 }],
      view_edges: [],
      members: {
        "uid:u_bob": {
          member_key: "uid:u_bob",
          display_name: "成员#01",
          hide_in_share: false,
          is_bot_confirmed: false,
        },
      },
    });
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:mock"),
      revokeObjectURL: vi.fn(),
    });

    const wrapper = mount(RecapStudioView);
    await flushPromises();

    // Open export wizard, modify title + anonymous mode WITHOUT clicking save, then export HTML
    const wizBtn = wrapper
      .findAll("button.btn-primary")
      .find((b) => b.text().includes("隐私裁剪与四形态导出"));
    await wizBtn!.trigger("click");

    const titleInput = wrapper.find('.orchestrator input[type="text"]');
    await titleInput.setValue("最终标题");
    const anonCheckbox = wrapper.find(".toggle-grid input[type='checkbox']");
    await anonCheckbox.setValue(true);

    const htmlBtn = wrapper
      .findAll("button")
      .find((b) => b.text().includes("导出单文件 HTML"));
    await htmlBtn!.trigger("click");
    await flushPromises();

    expect(updateSpy).toHaveBeenCalledTimes(1);
    expect(htmlSpy).toHaveBeenCalledTimes(1);
    expect(callOrder.slice(0, 2)).toEqual(["updatePlan", "exportPlanHtml"]);

    // Modify subtitle without clicking save, then click Freeze -> auto-saves before freezing
    const subInput = wrapper.findAll('.orchestrator input[type="text"]')[1];
    await subInput.setValue("新副标题");
    await wrapper.find("button.btn-freeze").trigger("click");
    await flushPromises();

    expect(updateSpy).toHaveBeenCalledTimes(2);
    expect(freezeSpy).toHaveBeenCalledTimes(1);
    expect(callOrder.slice(2, 4)).toEqual(["updatePlan", "freezePlan"]);

    // Frozen report with source_imports_removed=true STILL exports network via /api/plans/{id}/network
    const netBtn = wrapper
      .findAll("button")
      .find((b) => b.text().includes("导出关系网 PNG"));
    expect(netBtn!.attributes("disabled")).toBeUndefined();
    await netBtn!.trigger("click");
    await flushPromises();
    expect(planNetSpy).toHaveBeenCalledWith("plan_m3_01", "merged");
  });

  it.each([
    ["导出单文件 HTML", "exportPlanHtml"],
    ["ZIP", "exportPlanZip"],
    ["导出 PNG 海报", "exportPlanPoster"],
    ["导出关系网 PNG", "getPlanNetwork"],
  ] as const)("tells a rebuilt draft from a failed save before %s", async (label, method) => {
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_1";
    const plan = makePlan("editing");
    const rebuilt: RecapPlanDto = {
      ...plan,
      title: "新标题",
      version_pins: { ...plan.version_pins, dataset_scope_hash: "changed-scope" },
    };
    vi.spyOn(api, "listThemes").mockResolvedValue(mockThemes);
    vi.spyOn(api, "listGroupPlans").mockResolvedValue([plan]);
    vi.spyOn(api, "listPins").mockResolvedValue([]);
    vi.spyOn(api, "getPlanPreview")
      .mockResolvedValueOnce(makePreview("editing"))
      .mockResolvedValue({ ...makePreview("editing"), plan: rebuilt });
    vi.spyOn(api, "updatePlan")
      .mockRejectedValueOnce(new Error("HTTP 503"))
      .mockResolvedValue(rebuilt);
    const send = vi.spyOn(api, method).mockRejectedValue(new Error("stop here"));

    const wrapper = mount(RecapStudioView);
    await flushPromises();
    const click = async (text: string) => {
      const found = wrapper
        .findAll("button")
        .find((b) => b.text().includes(text) && !b.text().includes("四形态"));
      await found!.trigger("click");
      await flushPromises();
    };
    await wrapper
      .findAll("button.btn-primary")
      .find((b) => b.text().includes("隐私裁剪与四形态导出"))!
      .trigger("click");
    await wrapper.find('.orchestrator input[type="text"]').setValue("新标题");

    await click(label);
    expect(wrapper.get(".status-err").text()).toContain("自动保存未保存改动失败");
    expect(wrapper.find(".status-notice").exists()).toBe(false);

    await click(label);
    expect(wrapper.find(".status-err").exists()).toBe(false);
    expect(wrapper.get(".status-notice").text()).toContain("请核对预览后再点一次导出");
    expect(send).not.toHaveBeenCalled();

    await click(label);
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("stops before freezing when saving rebuilt the draft from an edited dataset", async () => {
    const store = useWorkbenchStore();
    store.activeGroupId = "grp_1";
    store.activeDatasetId = "ds_1";
    const plan = makePlan("editing");
    const rebuilt: RecapPlanDto = {
      ...plan,
      title: "新标题",
      plan_version: 3,
      version_pins: { ...plan.version_pins, dataset_scope_hash: "changed-scope" },
    };
    vi.spyOn(api, "listThemes").mockResolvedValue(mockThemes);
    vi.spyOn(api, "listGroupPlans").mockResolvedValue([plan]);
    vi.spyOn(api, "listPins").mockResolvedValue([]);
    vi.spyOn(api, "getPlanPreview")
      .mockResolvedValueOnce(makePreview("editing"))
      .mockResolvedValue({ ...makePreview("editing"), plan: rebuilt });
    vi.spyOn(api, "updatePlan").mockResolvedValue(rebuilt);
    const freeze = vi
      .spyOn(api, "freezePlan")
      .mockResolvedValue({ ...rebuilt, status: "frozen", frozen_at_ms: 1 });

    const wrapper = mount(RecapStudioView);
    await flushPromises();
    await wrapper.find('.orchestrator input[type="text"]').setValue("新标题");
    await wrapper.find("button.btn-freeze").trigger("click");
    await flushPromises();
    expect(freeze).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("草稿已按当前数据集重新统计");

    // The user reviewed the preview; the next click freezes.
    await wrapper.find("button.btn-freeze").trigger("click");
    await flushPromises();
    expect(freeze).toHaveBeenCalledTimes(1);
  });
});
