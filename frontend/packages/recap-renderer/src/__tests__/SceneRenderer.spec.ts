import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import PosterPreviewCard from "../components/PosterPreviewCard.vue";
import type { AiSceneSection, SceneBundle } from "../contracts/scene";
import SceneRenderer from "../SceneRenderer.vue";

function makeBundle(overrides: Partial<SceneBundle> = {}): SceneBundle {
  return {
    schemaVersion: "2.0.0",
    themeId: "yearbook",
    groupTitle: "合成测试群",
    subtitle: "百日阶段纪实",
    periodLabel: "2026 年 1 月 1 日 – 4 月 10 日，共 100 天，其中 91 天有人说话",
    periodBadge: "阶段回顾",
    frozen: true,
    sourceImportsRemoved: false,
    versionPins: {
      dataset_scope_hash: "abc123",
      algorithm_version: "3.0.0",
      lexicon_version: 2,
    },
    cards: [
      {
        id: "group-overview",
        title: "群聊概览",
        availability: "OK",
        evidenceTier: "recorded_fact",
        summaryText: "共记录有效发言 1,200 条。",
        kpis: [{ label: "有效发言", value: "1,200" }],
      },
      {
        id: "time-rhythm",
        title: "时间节奏",
        availability: "OK",
        evidenceTier: "recorded_fact",
        summaryText: "21:00 最活跃。",
        heatmap24x7: Array.from({ length: 7 }, () => Array.from({ length: 24 }, () => 3)),
        dailySeries: [
          { label: "2026-01-01", value: 10 },
          { label: "2026-01-02", value: 25 },
        ],
      },
      {
        id: "emotes-stickers",
        title: "表情包墙",
        availability: "OK",
        evidenceTier: "recorded_fact",
        summaryText: "热门表情包墙。",
        stickers: [
          { rank: 1, md5: "00000000000000000000000000000001", count: 22, dataUri: "data:image/png;base64,iVBORw0KGgo=" },
          { rank: 2, md5: "00000000000000000000000000000002", count: 14, dataUri: null },
        ],
      },
      {
        id: "missing-slot",
        title: "视频时长",
        availability: "MISSING_FIELD",
        evidenceTier: "recorded_fact",
        summaryText: "",
      },
    ],
    personalBundles: [
      {
        personId: "p01",
        displayName: "鲍勃",
        titleSnapshot: "复读宗师",
        rank: 1,
        validMessageCount: 320,
        activeDays: 45,
        longestStreakDays: 12,
        peakHour: 22,
        nightSharePct: 18.5,
        behaviorCode: "ENFJ",
        behaviorCard: {
          availability: "OK",
          evidenceTier: "algorithmic_inference",
          code: "ENFJ",
          hasBoundaryTie: false,
          disclaimer: "仅基于群内相对分位的趣味偏好标签，绝非心理人格测评。",
          axes: [
            {
              axis: "EI",
              title: "活跃密度",
              letter: "E",
              value: 7.1,
              median: 4.0,
              isBoundaryTie: false,
              leftLabel: "E 高频输出",
              rightLabel: "I 沉稳克制",
              formula: "valid / active_days",
            },
          ],
        },
        topWords: ["星灯社", "接龙"],
        topPartner: "卡罗尔",
        periodLabel: "2026-01-01 至 2026-04-10",
        periodBadge: "阶段回顾",
        epilogue: "感谢鲍勃。",
        cards: [
          {
            id: "personal-behavior-card",
            title: "群聊行为四字母卡",
            availability: "OK",
            evidenceTier: "algorithmic_inference",
            summaryText: "组合为 ENFJ",
            behaviorCard: {
              availability: "OK",
              evidenceTier: "algorithmic_inference",
              code: "ENFJ",
              hasBoundaryTie: false,
              disclaimer: "绝非心理人格测评。",
              axes: [
                {
                  axis: "EI",
                  title: "活跃密度",
                  letter: "E",
                  value: 7.1,
                  median: 4.0,
                  isBoundaryTie: false,
                  leftLabel: "E 高频输出",
                  rightLabel: "I 沉稳克制",
                  formula: "valid / active_days",
                },
              ],
            },
          },
        ],
      },
    ],
    posterSummary: {
      periodBadge: "阶段回顾",
      validMessages: 1200,
      speakerCount: 18,
      activeDays: 91,
      spanCalendarDays: 100,
      peakHour: 21,
      topWords: ["星灯社", "回顾工坊"],
      topStickers: [{ md5: "00000000000000000000000000000001", count: 22, dataUri: null }],
    },
    ...overrides,
  };
}

describe("SceneRenderer", () => {
  it("renders the group header, charts, and stickers, and says plainly why a chapter is left out", () => {
    const wrapper = mount(SceneRenderer, { props: { bundle: makeBundle() } });
    expect(wrapper.text()).toContain("合成测试群");
    expect(wrapper.find(".draft").exists()).toBe(false);
    expect(wrapper.text()).toContain("1,200");
    expect(wrapper.text()).toContain("没有图片");
    expect(wrapper.find("img.sticker-img").exists()).toBe(true);
    expect(wrapper.find('[data-availability="MISSING_FIELD"]').text()).toBe(
      "没有写“视频时长”：导出的聊天记录里没有这部分内容。",
    );
    expect(wrapper.findAll(".recap-card")).toHaveLength(3);
    expect(wrapper.text()).not.toMatch(/CHAPTER|指纹|MISSING_FIELD|abc123/);
    expect(wrapper.find("[role='img']").attributes("aria-label")).toContain("条");
  });

  it("shows editing notes in the workbench preview but not in exported files", () => {
    const bundle = makeBundle({ frozen: false, privacyWarnings: ["已隐藏 1 位成员"], aiReviewFlags: ["请核对"] });
    const preview = mount(SceneRenderer, { props: { bundle } });
    expect(preview.find(".editor-notes").text()).toContain("已隐藏 1 位成员");
    expect(preview.find(".draft").text()).toBe("草稿");
    const exported = mount(SceneRenderer, { props: { bundle, forReaders: true } });
    expect(exported.text()).not.toMatch(/已隐藏|请核对/);
  });

  it("ends with the closing chapter, after any AI zone", () => {
    const bundle = makeBundle();
    bundle.cards.push({
      id: "epilogue",
      kind: "epilogue",
      title: "写在最后",
      availability: "OK",
      evidenceTier: "recorded_fact",
      summaryText: "我们接着聊。",
    });
    const wrapper = mount(SceneRenderer, { props: { bundle } });
    expect(wrapper.find(".recap-cards").text()).not.toContain("我们接着聊");
    expect(wrapper.find(".closing").text()).toContain("我们接着聊");
  });

  it("switches themes locally without recomputation and switches between group and personal perspectives", async () => {
    const wrapper = mount(SceneRenderer, { props: { bundle: makeBundle() } });
    expect(wrapper.find(".recap-scene").attributes("data-theme")).toBe("yearbook");

    // Switch to neon theme
    const neonBtn = wrapper.findAll("button.theme-dot").find((b) => b.text().includes("暗黑霓虹"));
    expect(neonBtn).toBeDefined();
    await neonBtn!.trigger("click");
    expect(wrapper.find(".recap-scene").attributes("data-theme")).toBe("neon");

    // Switch to personal perspective
    const personalBtn = wrapper
      .findAll("button.tool-pill")
      .find((b) => b.text() === "个人回顾");
    expect(personalBtn).toBeDefined();
    await personalBtn!.trigger("click");

    expect(wrapper.text()).toContain("个人阶段回顾");
    expect(wrapper.text()).toContain("群头衔「复读宗师」");
    expect(wrapper.text()).toContain("ENFJ");
    expect(wrapper.text()).toContain("绝非心理人格测评");
  });

  it("renders PosterPreviewCard for both group and personal scopes", () => {
    const bundle = makeBundle({ themeId: "editorial" });
    const groupPoster = mount(PosterPreviewCard, { props: { bundle, scope: "group" } });
    expect(groupPoster.text()).toContain("合成测试群");
    expect(groupPoster.text()).toContain("1,200");

    const personalPoster = mount(PosterPreviewCard, {
      props: { bundle, scope: "personal", person: bundle.personalBundles![0] },
    });
    expect(personalPoster.text()).toContain("鲍勃");
    expect(personalPoster.text()).toContain("ENFJ");
  });
});

describe("AI copy zones", () => {
  const ai = (over: Partial<AiSceneSection>): AiSceneSection => ({
    id: over.kind ?? "x",
    kind: "stage",
    slot: "narrative",
    tier: "ai_interpretation",
    title: "开篇",
    text: "大家围着剧本聊了很久。",
    quotes: [],
    lines: [],
    evidenceCount: 5,
    evidenceLabels: ["2026-01-11 12:00"],
    reviewed: true,
    ...over,
  });
  const theatre = ai({
    kind: "theatre",
    tier: "ai_creative",
    title: "部室黄昏",
    text: "旧校舍三楼。",
    evidenceCount: 0,
    evidenceLabels: [],
    lines: [{ speaker: "鲍勃", text: "把灯打开吧。" }],
  });

  it("keeps older AI copy and awards apart from the chapters", () => {
    const quoted = ai({
      kind: "highlight",
      quotes: [{ sender: "鲍勃", tsLabel: "2026-01-11 12:00", text: "剧本杀开场了" }],
    });
    const wrapper = mount(SceneRenderer, {
      props: { bundle: makeBundle({ aiSections: [ai({}), quoted, theatre] }) },
    });
    const facts = wrapper.find(".recap-cards");
    const reading = wrapper.find("#zone-interpretation");
    const creation = wrapper.find("#zone-creative");
    expect(facts.text()).not.toContain("围着剧本");
    expect(wrapper.find(".contents").text()).toContain("AI 解读AI 创作");
    expect(reading.text()).toContain("依据 5 条聊天记录");
    expect(reading.find("blockquote").text()).toBe("剧本杀开场了");
    expect(reading.text()).not.toContain("把灯打开吧");
    expect(creation.text()).toContain("以下台词全部虚构");
    expect(creation.find("blockquote").exists()).toBe(false);
  });

  it("shows no AI zone when a report has none or the creative part is switched off", () => {
    const none = mount(SceneRenderer, { props: { bundle: makeBundle() } });
    expect(none.find(".ai-zone").exists()).toBe(false);
    expect(none.find(".recap-footer").text()).not.toContain("AI");
    const factsOnly = mount(SceneRenderer, { props: { bundle: makeBundle({ aiSections: [ai({})] }) } });
    expect(factsOnly.find("#zone-creative").exists()).toBe(false);
  });

  it("puts card comments on their card, personal copy on its owner, and labels poster lines", () => {
    const bundle = makeBundle();
    bundle.cards[0].aiSections = [ai({ kind: "microcopy", slot: "group-overview", title: "" })];
    bundle.personalBundles![0].aiSections = [ai({ kind: "closing", slot: "personal", text: "下次见。" })];
    bundle.posterSummary = { ...bundle.posterSummary, aiLines: ["下一页，继续写。"] };
    const group = mount(SceneRenderer, { props: { bundle } });
    expect(group.findAll(".recap-card")[0].text()).toContain("AI 写的");
    expect(group.text()).not.toContain("下次见。");
    const personal = mount(SceneRenderer, { props: { bundle, viewMode: "personal" } });
    expect(personal.find(".ai-zone").text()).toContain("下次见。");
    const poster = mount(PosterPreviewCard, { props: { bundle, scope: "group" } });
    expect(poster.find(".poster-ai").text()).toContain("AI 写的，不是统计结果");
  });

  it("shows stories, portraits, and meanings in place and says once that AI wrote them", () => {
    const story = { title: "剧本未完", text: "先写剧本。\n\n后来接龙。", quip: "谁也没写完。", quotes: [] };
    const bundle = makeBundle();
    bundle.cards = [
      { ...bundle.cards[0], story },
      {
        ...bundle.cards[0],
        id: "topics-words",
        title: "大家在聊什么",
        rankings: [{ rank: 1, label: "剧本", value: 9, note: "群里的固定话题" }],
      },
      {
        ...bundle.cards[0],
        id: "events-highlights",
        title: "名场面",
        highlights: [
          { badge: "热闹时刻", title: "开场记", summary: "1 月 11 日", text: "有人先起了头。", quip: "先笑场了。", ai: true },
          { badge: "热闹时刻", title: "没读过的", summary: "1 月 12 日" },
        ],
      },
    ];
    bundle.personalBundles![0].intro = { ...story, title: "开场的人" };
    const group = mount(SceneRenderer, { props: { bundle } });
    expect(group.find(".story").findAll("p")).toHaveLength(3);
    expect(group.find(".glossary").text()).toContain("剧本群里的固定话题");
    const [read, unread] = group.findAll(".moments li");
    expect(read.text()).toContain("AI 整理");
    expect(read.text()).toContain("有人先起了头。");
    expect(unread.text()).not.toContain("AI");
    expect(group.find(".recap-footer").text()).toContain("标着“AI”的文字");
    expect(group.text()).not.toContain("开场的人");
    const personal = mount(SceneRenderer, { props: { bundle, viewMode: "personal" } });
    expect(personal.find(".story").text()).toContain("开场的人");
  });

  it("stops calling chosen content the most frequent and leaves out an empty first sentence", () => {
    const card = {
      id: "memes-repeats",
      title: "群梗",
      availability: "OK" as const,
      evidenceTier: "recorded_fact" as const,
      summaryText: "",
      rankings: [{ rank: 1, label: "好耶", value: 9 }],
    };
    const auto = mount(SceneRenderer, { props: { bundle: makeBundle({ cards: [card] }) } });
    expect(auto.text()).toContain("说得最多的短句");
    expect(auto.find(".lead").exists()).toBe(false);
    const chosen = mount(SceneRenderer, {
      props: { bundle: makeBundle({ cards: [{ ...card, picked: ["phrases"] }] }) },
    });
    expect(chosen.text()).toContain("大家常说的短句");
    expect(chosen.text()).not.toContain("最多的短句");
  });

  it("hides the table of contents of either view on its own", () => {
    const cards = ["a", "b", "c"].map((id) => ({
      id,
      title: `第 ${id} 章`,
      availability: "OK" as const,
      evidenceTier: "recorded_fact" as const,
      summaryText: "内容",
    }));
    const person = { ...makeBundle().personalBundles![0], cards };
    const bundle = makeBundle({ cards, personalBundles: [person], showContents: false });
    const nav = (viewMode: "group" | "personal") =>
      mount(SceneRenderer, { props: { bundle, viewMode } }).find(".contents").exists();
    expect(nav("group")).toBe(false);
    expect(nav("personal")).toBe(true);
  });

  it("shows only the poster list that has content", () => {
    const bundle = makeBundle({ posterSummary: { topSpeakers: [{ name: "鲍勃", count: 5 }], topPairs: [] } });
    const poster = mount(PosterPreviewCard, { props: { bundle } });
    expect(poster.findAll(".poster-col")).toHaveLength(1);
    expect(poster.text()).not.toContain("聊得最多的两个人");
  });
});
