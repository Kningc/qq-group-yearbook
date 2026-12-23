<script setup lang="ts">
import { Expand } from "@element-plus/icons-vue";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import FilterBar from "./app/FilterBar.vue";
import { PAGES } from "./app/pages";
import SideNav from "./app/SideNav.vue";
import ErrorNotice from "./shared/components/ErrorNotice.vue";
import AiDock from "./shared/ai/AiDock.vue";
import MessageDrawer from "./shared/components/MessageDrawer.vue";
import { useWorkbenchStore } from "./stores/workbench";

const store = useWorkbenchStore();
const route = useRoute();
const router = useRouter();
const menuOpen = ref(false);

const page = computed(() => PAGES.find((p) => p.id === route.name) ?? null);
/** What the page still needs, if anything, before it can show data. */
const missing = computed(() => {
  const needs = page.value?.needs;
  if (needs === "dataset" && !store.activeDatasetId) return "还没有可以分析的数据集";
  if (needs === "group" && !store.activeGroupId) return "还没有导入任何群";
  return null;
});

onMounted(async () => {
  await store.bootstrap();
  if (!store.error && !store.groups.length) void router.replace({ name: "imports" });
});
</script>

<template>
  <div class="shell">
    <aside class="shell__side"><SideNav /></aside>
    <el-drawer v-model="menuOpen" direction="ltr" size="264px" :with-header="false" class="shell__menu">
      <SideNav @navigate="menuOpen = false" />
    </el-drawer>

    <div class="shell__main">
      <header v-if="page" class="shell__head">
        <div class="cluster shell__title">
          <el-button class="shell__menu-button" :icon="Expand" aria-label="打开菜单" @click="menuOpen = true" />
          <h1>{{ page.title }}</h1>
          <p class="note">{{ page.summary }}</p>
        </div>
        <FilterBar v-if="page.filters.length && store.activeDatasetId" :filters="page.filters" />
      </header>

      <main class="shell__content" :aria-busy="store.loading">
        <ErrorNotice
          :message="store.error"
          :retry="() => (store.activeDatasetId ? store.refreshMetrics() : store.bootstrap())"
        />
        <el-skeleton v-if="missing && !store.ready" animated :rows="6" />
        <el-empty v-else-if="missing" :description="missing">
          <el-button type="primary" @click="router.push({ name: 'imports' })">去导入聊天记录</el-button>
        </el-empty>
        <RouterView v-else />
      </main>
    </div>
    <MessageDrawer />
    <AiDock />
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: 236px minmax(0, 1fr);
  min-height: 100vh;
}
.shell__side {
  position: sticky;
  top: 0;
  height: 100vh;
  padding: 20px 14px;
  overflow-y: auto;
  border-right: 1px solid var(--line);
  background: var(--side);
}
.shell__main {
  min-width: 0;
  max-width: 1440px;
  padding: 28px 36px 72px;
}
.shell__head {
  display: grid;
  gap: 16px;
  margin-bottom: 32px;
}
.shell__title {
  align-items: baseline;
}
h1 {
  margin: 0;
  font-size: 26px;
  font-weight: 700;
  line-height: 1.3;
}
.shell__menu-button {
  display: none;
  align-self: center;
}
.shell__content {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
}
@media (max-width: 960px) {
  .shell {
    grid-template-columns: minmax(0, 1fr);
  }
  .shell__side {
    display: none;
  }
  .shell__menu-button {
    display: inline-flex;
  }
  .shell__main {
    padding: 18px 18px 56px;
  }
}
</style>

<style>
.shell__menu {
  background: var(--side);
}
</style>
