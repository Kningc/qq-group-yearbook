<script setup lang="ts">
import { defineAsyncComponent, onMounted } from "vue";
import ContextDrawer from "./shared/components/ContextDrawer.vue";
import GlobalFilterBar from "./shared/components/GlobalFilterBar.vue";
import { useWorkbenchStore, type WorkbenchTab } from "./stores/workbench";

const ImportsView = defineAsyncComponent(() => import("./features/imports/ImportsView.vue"));
const OverviewView = defineAsyncComponent(() => import("./features/overview/OverviewView.vue"));
const MembersView = defineAsyncComponent(() => import("./features/members/MembersView.vue"));
const NetworkEvolutionView = defineAsyncComponent(
  () => import("./features/network/NetworkEvolutionView.vue"),
);
const CompareView = defineAsyncComponent(() => import("./features/compare/CompareView.vue"));
const TopicsLexiconView = defineAsyncComponent(
  () => import("./features/topics/TopicsLexiconView.vue"),
);
const EventsHighlightsView = defineAsyncComponent(
  () => import("./features/events/EventsHighlightsView.vue"),
);
const MediaEmoteView = defineAsyncComponent(() => import("./features/media/MediaEmoteView.vue"));
const SearchView = defineAsyncComponent(() => import("./features/search/SearchView.vue"));
const GovernanceView = defineAsyncComponent(
  () => import("./features/governance/GovernanceView.vue"),
);
const RecapStudioView = defineAsyncComponent(
  () => import("./features/studio/RecapStudioView.vue"),
);
const AiWorkbenchView = defineAsyncComponent(() => import("./features/ai/AiWorkbenchView.vue"));
const QaDiagnosticsView = defineAsyncComponent(() => import("./features/qa/QaDiagnosticsView.vue"));

const store = useWorkbenchStore();

const navItems: { id: WorkbenchTab; label: string; sub: string }[] = [
  { id: "imports", label: "导入与数据集", sub: "QCE 接入 · 任务重试" },
  { id: "overview", label: "概览与节奏", sub: "热力图 · 月历 · 互动" },
  { id: "members", label: "成员与头衔", sub: "画像 · 词汇指纹 · 头衔" },
  { id: "network", label: "互动网络与演化", sub: "图谱 · 搭档对比 · 月度演化" },
  { id: "compare", label: "对比与变化解释", sub: "两时段 · 群史观测 · 跨群汇总" },
  { id: "topics", label: "话题、词库与记忆", sub: "热词兴衰 · 词库 · 考古" },
  { id: "events", label: "事件、传播与名场面", sub: "平行话题 · 传播线 · 候选池" },
  { id: "media", label: "媒体与表情", sub: "实图墙 · 四类表情 · 覆盖" },
  { id: "search", label: "全文与组合检索", sub: "三层中文 + Emoji" },
  { id: "governance", label: "身份与机器人治理", sub: "别名覆盖 · 机器人确认" },
  { id: "studio", label: "回顾工坊", sub: "编排 · 多主题 · 冻结 · 海报" },
  { id: "ai", label: "AI 叙事", sub: "可选 · 预览确认 · 复核" },
  { id: "qa", label: "质量诊断与预览", sub: "六层漏斗 · 简版预览" },
];

onMounted(() => {
  void store.bootstrap();
});
</script>

<template>
  <div class="app-layout">
    <aside class="sidebar">
      <div class="brand">
        <h1>QQ Group Yearbook</h1>
        <span>本地群聊分析工作台</span>
      </div>

      <nav class="nav-list" aria-label="工作台主导航">
        <button
          v-for="item in navItems"
          :key="item.id"
          type="button"
          class="nav-btn"
          :class="{ 'nav-btn--active': store.activeTab === item.id }"
          @click="store.activeTab = item.id"
        >
          <strong>{{ item.label }}</strong>
          <small>{{ item.sub }}</small>
        </button>
      </nav>
    </aside>

    <div class="main-col">
      <GlobalFilterBar />

      <div v-if="store.error" class="global-err">
        <span>请求失败：{{ store.error }}</span>
        <button type="button" class="retry-btn" @click="store.refreshMetrics()">重试加载</button>
      </div>

      <main class="content-area">
        <ImportsView v-if="store.activeTab === 'imports'" />
        <OverviewView v-else-if="store.activeTab === 'overview'" />
        <MembersView v-else-if="store.activeTab === 'members'" />
        <NetworkEvolutionView v-else-if="store.activeTab === 'network'" />
        <CompareView v-else-if="store.activeTab === 'compare'" />
        <TopicsLexiconView v-else-if="store.activeTab === 'topics'" />
        <EventsHighlightsView v-else-if="store.activeTab === 'events'" />
        <MediaEmoteView v-else-if="store.activeTab === 'media'" />
        <SearchView v-else-if="store.activeTab === 'search'" />
        <GovernanceView v-else-if="store.activeTab === 'governance'" />
        <RecapStudioView v-else-if="store.activeTab === 'studio'" />
        <AiWorkbenchView v-else-if="store.activeTab === 'ai'" />
        <QaDiagnosticsView v-else />
      </main>
    </div>

    <ContextDrawer />
  </div>
</template>

<style>
* {
  box-sizing: border-box;
}
body {
  margin: 0;
  background: #f1f5f9;
  color: #0f172a;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", sans-serif;
}
</style>

<style scoped>
.app-layout {
  display: grid;
  grid-template-columns: 224px 1fr;
  min-height: 100vh;
}
.sidebar {
  background: #0f172a;
  color: #f8fafc;
  padding: 18px 12px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.brand h1 {
  margin: 0;
  font-size: 17px;
  letter-spacing: 0.02em;
}
.brand span {
  font-size: 11px;
  color: #94a3b8;
}
.nav-list {
  display: grid;
  gap: 6px;
}
.nav-btn {
  text-align: left;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: transparent;
  color: #e2e8f0;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.nav-btn:hover {
  background: rgba(255, 255, 255, 0.06);
}
.nav-btn--active,
.nav-btn--active:hover {
  background: #0f766e;
  color: #ffffff;
}
.nav-btn strong {
  font-size: 13px;
}
.nav-btn small {
  font-size: 11px;
  opacity: 0.78;
}
.main-col {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.global-err {
  margin: 12px 18px 0;
  padding: 10px 14px;
  border-radius: 8px;
  background: #fee2e2;
  color: #991b1b;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.retry-btn {
  height: 28px;
  padding: 0 10px;
  border: 1px solid #991b1b;
  border-radius: 6px;
  background: #ffffff;
  color: #991b1b;
  font-size: 12px;
  cursor: pointer;
}
.content-area {
  padding: 18px;
  flex: 1;
}
</style>
