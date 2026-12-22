<script setup lang="ts">
import { computed } from "vue";
import type { InteractionScope } from "../api/client";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();

const memberOptions = computed(() => Object.values(store.memberMap));

function onDatasetChange(event: Event): void {
  const id = (event.target as HTMLSelectElement).value;
  if (id) void store.selectDataset(id);
}

function onScopeChange(event: Event): void {
  store.filters.interactionScope = (event.target as HTMLSelectElement).value as InteractionScope;
  void store.refreshMetrics();
}

function onTimezoneChange(event: Event): void {
  store.filters.timezone = (event.target as HTMLSelectElement).value;
  void store.refreshMetrics();
}

function onMemberChange(event: Event): void {
  const val = (event.target as HTMLSelectElement).value;
  store.filters.memberKey = val || null;
  void store.refreshMetrics();
}

function onElemTypeChange(event: Event): void {
  const val = (event.target as HTMLSelectElement).value;
  store.filters.elemType = val || null;
  void store.refreshMetrics();
}

function onDateChange(): void {
  void store.refreshMetrics();
}
</script>

<template>
  <section class="filter-bar" aria-label="全局筛选栏">
    <div class="filter-item">
      <label for="f-dataset">数据集</label>
      <select
        id="f-dataset"
        :value="store.activeDatasetId ?? ''"
        :disabled="store.datasets.length === 0"
        @change="onDatasetChange"
      >
        <option v-if="store.datasets.length === 0" value="">暂无数据集</option>
        <option v-for="ds in store.datasets" :key="ds.dataset_id" :value="ds.dataset_id">
          {{ ds.name }}
        </option>
      </select>
    </div>

    <div class="filter-item">
      <label for="f-scope">互动/机器人范围</label>
      <select id="f-scope" :value="store.filters.interactionScope" @change="onScopeChange">
        <option value="all">全部互动 (all)</option>
        <option value="human_only">纯成员 (human_only)</option>
        <option value="bot_human">人机互动 (bot_human)</option>
      </select>
    </div>

    <div class="filter-item">
      <label for="f-member">成员</label>
      <select id="f-member" :value="store.filters.memberKey ?? ''" @change="onMemberChange">
        <option value="">全部成员</option>
        <option v-for="m in memberOptions" :key="m.member_key" :value="m.member_key">
          {{ m.display_name }}{{ m.is_bot_confirmed ? " [BOT]" : "" }}
        </option>
      </select>
    </div>

    <div class="filter-item">
      <label for="f-type">消息类型</label>
      <select id="f-type" :value="store.filters.elemType ?? ''" @change="onElemTypeChange">
        <option value="">全部类型</option>
        <option value="text">文本</option>
        <option value="markdown">Markdown</option>
        <option value="photo">普通图片</option>
        <option value="sticker">自定义贴纸</option>
        <option value="face">QQ 表情</option>
        <option value="market_face">商城表情</option>
        <option value="json">卡片分享</option>
        <option value="forward">合并转发</option>
        <option value="file">文件</option>
      </select>
    </div>

    <div class="filter-item">
      <label for="f-start">开始日期</label>
      <input
        id="f-start"
        v-model="store.filters.startDate"
        type="date"
        @change="onDateChange"
      >
    </div>

    <div class="filter-item">
      <label for="f-end">结束日期</label>
      <input id="f-end" v-model="store.filters.endDate" type="date" @change="onDateChange">
    </div>

    <div class="filter-item">
      <label for="f-tz">时区</label>
      <select id="f-tz" :value="store.filters.timezone" @change="onTimezoneChange">
        <option value="Asia/Shanghai">北京时间 (UTC+8)</option>
        <option value="UTC">UTC</option>
        <option value="Asia/Tokyo">东京 (UTC+9)</option>
        <option value="America/Los_Angeles">洛杉矶</option>
      </select>
    </div>

    <button type="button" class="btn-reset" @click="store.resetFilters()">重置筛选</button>
  </section>
</template>

<style scoped>
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px 14px;
  padding: 12px 18px;
  background: #ffffff;
  border-bottom: 1px solid #e2e8f0;
}
.filter-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.filter-item label {
  font-size: 11px;
  font-weight: 600;
  color: #64748b;
}
.filter-item select,
.filter-item input {
  height: 32px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  font-size: 13px;
  background: #fff;
  color: #0f172a;
}
.filter-item select {
  max-width: 280px;
  text-overflow: ellipsis;
}
.btn-reset {
  height: 32px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #f8fafc;
  color: #334155;
  font-size: 12px;
  cursor: pointer;
}
</style>
