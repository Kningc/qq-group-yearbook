<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import { formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

interface Diagnostics {
  seq_gap_count: number;
  out_of_order_same_second_count: number;
  resolved_reply_msgs: number;
  total_reply_msgs: number;
  cross_window_reply_count: number;
  unresolved_reply_count: number;
  self_reply_count: number;
  system_count: number;
  recalled_count: number;
  video_duration_availability: string;
  audio_availability: string;
}
interface Coverage {
  send_hit: number;
  send_total: number;
}

const store = useWorkbenchStore();
const router = useRouter();
const data = <T,>(id: string) => computed(() => (store.metrics[id]?.data ?? null) as T | null);
const diagnostics = data<Diagnostics>("qa.diagnostics");
const assets = data<{ sticker: Coverage; photo: Coverage }>("qa.local_assets");
const overview = data<{ funnel: Record<string, number> }>("group.overview");

const steps = computed(() => {
  const f = overview.value?.funnel;
  if (!f) return [];
  return [
    { name: "文件里的记录", note: "", count: f.input_record_count },
    { name: "能读懂的", note: `${formatNumber(f.malformed_record_count ?? 0)} 条损坏，已跳过`, count: f.parsed_record_count },
    { name: "去掉重复后", note: `${formatNumber(f.duplicate_record_count ?? 0)} 条重复`, count: f.unique_message_count },
    { name: "真正的发言", note: "不含系统消息和撤回", count: f.valid_message_count },
    { name: "有文字可以分析", note: "用于热词等统计", count: f.analyzable_text_message_count },
  ].map((s) => ({ ...s, count: s.count ?? 0 }));
});

const share = (hit: number, total: number) =>
  total ? `${formatNumber(hit)} / ${formatNumber(total)}（${formatPercent(hit / total)}）` : "没有";
const checks = computed(() => {
  const d = diagnostics.value;
  if (!d) return [];
  const rows = [
    {
      name: "消息编号的空缺",
      value: `${formatNumber(d.seq_gap_count)} 处`,
      note: "空缺处可能有消息没有导出。",
    },
    {
      name: "找得到原消息的引用",
      value: share(d.resolved_reply_msgs, d.total_reply_msgs),
      note: `${formatNumber(d.unresolved_reply_count)} 条找不到原消息，${formatNumber(d.cross_window_reply_count)} 条引用了筛选范围以外的消息。`,
    },
    { name: "引用自己", value: `${formatNumber(d.self_reply_count)} 条`, note: "不计入互动。" },
    {
      name: "系统消息和撤回",
      value: `${formatNumber(d.system_count)} 条系统消息，${formatNumber(d.recalled_count)} 条撤回`,
      note: "不计入发言。",
    },
    {
      name: "同一秒内顺序颠倒",
      value: `${formatNumber(d.out_of_order_same_second_count)} 处`,
      note: "已按消息编号重新排好。",
    },
  ];
  if (assets.value) {
    const { sticker, photo } = assets.value;
    rows.push(
      { name: "贴纸图片在本地的", value: share(sticker.send_hit, sticker.send_total), note: "缺图不影响次数和名次。" },
      { name: "照片在本地的", value: share(photo.send_hit, photo.send_total), note: "缺图不影响次数和名次。" },
    );
  }
  return rows;
});
</script>

<template>
  <el-skeleton v-if="!overview && store.loading" animated :rows="10" />
  <div v-else class="page-stack">
    <PageSection title="从文件到统计" note="每一步留下多少条记录。">
      <RankList :id="(s) => s.name" :items="steps" :value="(s) => s.count" :text="(s) => `${formatNumber(s.count)} 条`">
        <template #default="{ item }">
          {{ item.name }}<span class="note step">{{ item.note }}</span>
        </template>
      </RankList>
    </PageSection>

    <PageSection v-if="diagnostics" title="逐项检查">
      <el-table :data="checks" row-key="name">
        <el-table-column prop="name" label="项目" min-width="150" />
        <el-table-column prop="value" label="结果" min-width="200" />
        <el-table-column prop="note" label="有什么影响" min-width="260" />
      </el-table>
      <div>
        <p v-if="diagnostics.video_duration_availability !== 'OK'" class="cluster">
          视频时长 <AvailabilityState :status="diagnostics.video_duration_availability" />
        </p>
        <p v-if="diagnostics.audio_availability !== 'OK'" class="cluster">
          语音时长 <AvailabilityState :status="diagnostics.audio_availability" />
        </p>
      </div>
    </PageSection>

    <PageSection title="发现记录不完整？">
      <p class="note">重新导出更完整的记录后再导入一次，两份可以合并成一个数据集，重复的消息只算一次。</p>
      <div><el-button @click="router.push({ name: 'imports' })">去导入与数据集</el-button></div>
    </PageSection>
  </div>
</template>

<style scoped>
.step {
  display: block;
}
</style>
