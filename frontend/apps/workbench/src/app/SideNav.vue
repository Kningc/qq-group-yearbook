<script setup lang="ts">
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
    <p class="note local">数据只保存在这台电脑上</p>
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
.local {
  margin-top: auto;
  padding: 0 10px;
  font-size: 12px;
}
</style>
