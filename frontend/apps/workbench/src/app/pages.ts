/** Every page of the workbench: its name, place in the menu, and which filters affect it. */
import {
  Calendar,
  ChatDotRound,
  Collection,
  DataLine,
  DocumentChecked,
  FolderOpened,
  MagicStick,
  Memo,
  Picture,
  Search,
  Share,
  Switch,
  User,
} from "@element-plus/icons-vue";
import type { Component } from "vue";

export type FilterKey = "scope" | "member" | "type" | "dates" | "timezone";

export interface PageDef {
  id: string;
  title: string;
  summary: string;
  icon: Component;
  /** Only filters that change what this page shows. */
  filters: FilterKey[];
  /** What has to be selected before the page can show anything. */
  needs: "dataset" | "group" | null;
  load: () => Promise<{ default: Component }>;
}

const ALL_FILTERS: FilterKey[] = ["scope", "member", "type", "dates", "timezone"];

export const PAGE_GROUPS: { name: string; pages: PageDef[] }[] = [
  {
    name: "分析",
    pages: [
      {
        id: "overview",
        title: "概览",
        summary: "这个群有多热闹，什么时候最热闹。",
        icon: DataLine,
        filters: ALL_FILTERS,
        needs: "dataset",
        load: () => import("../features/overview/OverviewView.vue"),
      },
      {
        id: "members",
        title: "成员",
        summary: "每个人说了多少、什么时候说、爱用哪些词。",
        icon: User,
        filters: ALL_FILTERS,
        needs: "dataset",
        load: () => import("../features/members/MembersView.vue"),
      },
      {
        id: "network",
        title: "互动网络",
        summary: "谁常和谁说话，关系怎么随时间变化。",
        icon: Share,
        filters: ["scope", "dates", "timezone"],
        needs: "dataset",
        load: () => import("../features/network/NetworkView.vue"),
      },
      {
        id: "topics",
        title: "话题与词库",
        summary: "热词的起落、群里的梗，以及分词规则。",
        icon: ChatDotRound,
        filters: ALL_FILTERS,
        needs: "dataset",
        load: () => import("../features/topics/TopicsView.vue"),
      },
      {
        id: "events",
        title: "事件与名场面",
        summary: "回看聊得最凶的时刻，挑出值得放进回顾的片段。",
        icon: Calendar,
        filters: ["scope", "dates", "timezone"],
        needs: "dataset",
        load: () => import("../features/events/EventsView.vue"),
      },
      {
        id: "media",
        title: "图片与表情",
        summary: "群里最常用的贴纸、表情和 Emoji。",
        icon: Picture,
        filters: ALL_FILTERS,
        needs: "dataset",
        load: () => import("../features/media/MediaView.vue"),
      },
      {
        id: "compare",
        title: "对比",
        summary: "两个时段或两个群之间，差别在哪里、由谁带来。",
        icon: Switch,
        filters: ["scope", "timezone"],
        needs: "dataset",
        load: () => import("../features/compare/CompareView.vue"),
      },
      {
        id: "search",
        title: "搜索原文",
        summary: "按关键词、成员和类型查找聊天记录。",
        icon: Search,
        filters: ALL_FILTERS,
        needs: "dataset",
        load: () => import("../features/search/SearchView.vue"),
      },
    ],
  },
  {
    name: "制作",
    pages: [
      {
        id: "studio",
        title: "回顾工坊",
        summary: "把统计排成一份可以分享的群聊回顾。",
        icon: Collection,
        filters: [],
        needs: "group",
        load: () => import("../features/studio/StudioView.vue"),
      },
      {
        id: "ai",
        title: "AI 叙事",
        summary: "可选功能。每次发送前都会先给你看完整内容。",
        icon: MagicStick,
        filters: ["scope", "timezone"],
        needs: null,
        load: () => import("../features/ai/AiWorkbenchView.vue"),
      },
    ],
  },
  {
    name: "数据",
    pages: [
      {
        id: "imports",
        title: "导入与数据集",
        summary: "导入聊天记录，合并多份导出，管理分析范围。",
        icon: FolderOpened,
        filters: [],
        needs: null,
        load: () => import("../features/imports/ImportsView.vue"),
      },
      {
        id: "governance",
        title: "成员名与机器人",
        summary: "改显示名、隐藏成员、确认哪些账号是机器人。",
        icon: Memo,
        filters: [],
        needs: "group",
        load: () => import("../features/governance/GovernanceView.vue"),
      },
      {
        id: "qa",
        title: "数据质量",
        summary: "导入了多少、缺了什么，哪些统计会受影响。",
        icon: DocumentChecked,
        filters: ALL_FILTERS,
        needs: "dataset",
        load: () => import("../features/qa/QualityView.vue"),
      },
    ],
  },
];

export const PAGES: PageDef[] = PAGE_GROUPS.flatMap((g) => g.pages);
