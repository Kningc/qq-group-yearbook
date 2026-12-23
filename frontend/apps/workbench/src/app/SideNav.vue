<script setup lang="ts">
import { QuestionFilled } from "@element-plus/icons-vue";
import { PROJECT_PAGE_URL, PROJECT_REPO_URL } from "@qq-group-yearbook/recap-renderer";
import { computed } from "vue";
import { useWorkbenchStore } from "../stores/workbench";
import { PAGE_GROUPS } from "./pages";

defineEmits<{ (e: "navigate"): void }>();
const store = useWorkbenchStore();
const groupId = computed({
  get: () => store.activeGroupId ?? undefined,
  set: (id) => id && void store.selectGroup(id),
});
const datasetId = computed({
  get: () => store.activeDatasetId ?? undefined,
  set: (id) => id && void store.selectDataset(id),
});
</script>

<template>
  <div class="side">
    <p class="brand"><span class="brand__mark" aria-hidden="true">鉴</span>QQ 群年鉴</p>

    <div v-if="store.groups.length" class="stack scope">
      <label v-if="store.groups.length > 1" class="labelled">
        群
        <el-select v-model="groupId" aria-label="群">
          <el-option v-for="g in store.groups" :key="g.group_id" :value="g.group_id" :label="g.group_name" />
        </el-select>
      </label>
      <label class="labelled">
        数据集
        <el-select
          v-model="datasetId"
          aria-label="数据集"
          placeholder="没有数据集"
          :disabled="!store.datasets.length"
          :title="store.datasets.find((d) => d.dataset_id === datasetId)?.name"
        >
          <el-option v-for="d in store.datasets" :key="d.dataset_id" :value="d.dataset_id" :label="d.name" />
        </el-select>
      </label>
    </div>

    <nav aria-label="主导航">
      <div v-for="group in PAGE_GROUPS" :key="group.name" class="nav-group">
        <p>{{ group.name }}</p>
        <RouterLink
          v-for="page in group.pages"
          :key="page.id"
          :to="{ name: page.id }"
          class="nav-link"
          active-class="nav-link--active"
          @click="$emit('navigate')"
        >
          <el-icon :size="17"><component :is="page.icon" /></el-icon>{{ page.title }}
        </RouterLink>
      </div>
    </nav>
    <div class="links">
      <a :href="PROJECT_REPO_URL" target="_blank" rel="noopener noreferrer" aria-label="GitHub 仓库" title="GitHub 仓库">
        <svg viewBox="0 0 16 16" width="17" height="17" fill="currentColor" aria-hidden="true">
          <path
            d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8"
          />
        </svg>
      </a>
      <a :href="PROJECT_PAGE_URL" target="_blank" rel="noopener noreferrer" aria-label="项目介绍" title="项目介绍">
        <el-icon :size="18"><QuestionFilled /></el-icon>
      </a>
    </div>
  </div>
</template>

<style scoped>
.side {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-height: 100%;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 17px;
  font-weight: 700;
}
.brand__mark {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  background: var(--ink);
  color: #fff;
  font-size: 15px;
}
.scope {
  gap: 10px;
}
nav {
  display: grid;
  gap: 18px;
}
.nav-group {
  display: grid;
  gap: 2px;
}
.nav-group p {
  margin: 0 0 4px 10px;
  color: var(--ink-3);
  font-size: 12px;
}
.nav-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  border-radius: 6px;
  color: var(--ink-2);
  text-decoration: none;
}
.nav-link:hover {
  background: var(--line);
  color: var(--ink);
}
.nav-link:focus-visible {
  outline: 2px solid var(--accent);
}
.nav-link--active,
.nav-link--active:hover {
  background: var(--ink);
  color: #fff;
}
.links {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: auto;
}
.links a {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 6px;
  color: var(--ink-2);
}
.links a:hover {
  background: var(--line);
  color: var(--ink);
}
.links a:focus-visible {
  outline: 2px solid var(--accent);
}
</style>
