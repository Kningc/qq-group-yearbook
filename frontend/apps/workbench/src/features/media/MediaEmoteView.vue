<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api } from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import type { ChartOption } from "../../shared/charts/echarts";
import EChartBox from "../../shared/components/EChartBox.vue";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();
const brokenThumbs = ref<Record<string, boolean>>({});
const cacheMsg = ref<string | null>(null);

watch(
  () => store.activeDatasetId,
  () => {
    brokenThumbs.value = {};
    cacheMsg.value = null;
  },
);

async function clearThumbCache(): Promise<void> {
  const res = await api.clearThumbnailCache();
  cacheMsg.value = `已清理缩略图缓存：${res.removed_files} 个文件（释放 ${(res.freed_bytes / 1024).toFixed(1)} KiB）。`;
}

const mediaData = computed(
  () => (store.metrics["media.overview"]?.data ?? null) as Record<string, unknown> | null,
);
const emoteData = computed(
  () => (store.metrics["emote.overview"]?.data ?? null) as Record<string, unknown> | null,
);
const localAssets = computed(
  () => (store.metrics["qa.local_assets"]?.data ?? null) as Record<string, unknown> | null,
);

const emotePieOption = computed<ChartOption>(() => {
  const e = emoteData.value;
  if (!e) return {};
  return {
    tooltip: { trigger: "item" },
    series: [
      {
        type: "pie",
        radius: ["42%", "72%"],
        data: [
          { name: "自定义贴纸", value: Number(e.sticker_count ?? 0) },
          { name: "QQ 内置表情", value: Number(e.qq_face_count ?? 0) },
          { name: "商城表情", value: Number(e.market_face_count ?? 0) },
          { name: "Unicode Emoji", value: Number(e.unicode_emoji_count ?? 0) },
        ],
      },
    ],
  };
});

const faceBlock = computed(() => (emoteData.value?.face ?? {}) as Record<string, unknown>);
const marketBlock = computed(() => (emoteData.value?.market ?? {}) as Record<string, unknown>);
const packBlock = computed(() => (emoteData.value?.pack ?? {}) as Record<string, unknown>);
const emojiBlock = computed(() => (emoteData.value?.emoji ?? {}) as Record<string, unknown>);
const videoBlock = computed(() => (mediaData.value?.video ?? {}) as Record<string, unknown>);
const audioBlock = computed(() => (mediaData.value?.audio ?? {}) as Record<string, unknown>);
const stickerCov = computed(() => (localAssets.value?.sticker ?? null) as Record<string, number> | null);
const photoCov = computed(() => (localAssets.value?.photo ?? null) as Record<string, number> | null);

function pct(val: number | undefined): string {
  return `${((val ?? 0) * 100).toFixed(1)}%`;
}
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <section v-if="mediaData" class="kpi-grid">
      <div class="kpi-card">
        <span>含图消息</span>
        <strong>{{ Number(mediaData.image_msg_count ?? 0).toLocaleString() }}</strong>
      </div>
      <div class="kpi-card">
        <span>普通图片 (photo)</span>
        <strong>{{ Number(mediaData.photo_elem_count ?? 0).toLocaleString() }}</strong>
      </div>
      <div class="kpi-card">
        <span>自定义贴纸 (sticker)</span>
        <strong>{{ Number(mediaData.sticker_elem_count ?? 0).toLocaleString() }}</strong>
      </div>
      <div class="kpi-card">
        <span>视频消息</span>
        <strong>{{ Number(videoBlock.count ?? 0) }}</strong>
        <AvailabilityState
          v-if="videoBlock.duration_availability"
          :status="String(videoBlock.duration_availability)"
        />
      </div>
      <div class="kpi-card">
        <span>语音消息</span>
        <strong>{{ Number(audioBlock.count ?? 0) }}</strong>
        <AvailabilityState
          v-if="audioBlock.availability"
          :status="String(audioBlock.availability)"
        />
      </div>
      <div class="kpi-card">
        <span>卡片 / 转发包 / 文件</span>
        <strong>
          {{ Number((mediaData.cards as Record<string, number>)?.count ?? 0) }} /
          {{ Number((mediaData.forward as Record<string, number>)?.pack_count ?? 0) }} /
          {{ Number((mediaData.file as Record<string, number>)?.count ?? 0) }}
        </strong>
      </div>
    </section>

    <section class="panel-grid">
      <div class="panel">
        <h3>四类表情占比（A 类纯 JSON 事实）</h3>
        <EChartBox v-if="emoteData" :option="emotePieOption" height="240px" />
      </div>

      <div class="panel">
        <div class="row-between">
          <h3>B 类本地 resources/ 三口径覆盖率（不影响排行）</h3>
          <button type="button" class="link-btn" @click="clearThumbCache">清空缩略图缓存</button>
        </div>
        <p v-if="cacheMsg" class="hint">{{ cacheMsg }}</p>
        <p class="hint">删除 resources/ 目录后，左侧 A 类统计与名次 0 变动；本诊断卡实时随磁盘重算。</p>
        <div v-if="stickerCov && photoCov" class="cov-grid">
          <div class="cov-card">
            <strong>自定义贴纸 (sticker)</strong>
            <p>发送覆盖：{{ stickerCov.send_hit }} / {{ stickerCov.send_total }} ({{ pct(stickerCov.send_coverage_rate) }})</p>
            <p>唯一 MD5：{{ stickerCov.unique_md5_hit }} / {{ stickerCov.unique_md5_total }} ({{ pct(stickerCov.unique_md5_coverage_rate) }})</p>
            <p>Top-10 命中：{{ stickerCov.top_n_hit }} / {{ stickerCov.top_n_total }}</p>
          </div>
          <div class="cov-card">
            <strong>普通图片 (photo)</strong>
            <p>发送覆盖：{{ photoCov.send_hit }} / {{ photoCov.send_total }} ({{ pct(photoCov.send_coverage_rate) }})</p>
            <p>唯一 MD5：{{ photoCov.unique_md5_hit }} / {{ photoCov.unique_md5_total }} ({{ pct(photoCov.unique_md5_coverage_rate) }})</p>
            <p>Top-10 命中：{{ photoCov.top_n_hit }} / {{ photoCov.top_n_total }}</p>
          </div>
        </div>
      </div>
    </section>

    <section class="panel">
      <h3>实图表情包墙 Top 20（接通安全缩略图缓存 + 同 MD5 回填 + 缺图占位保名次）</h3>
      <div class="sticker-wall">
        <div
          v-for="item in ((packBlock.top_stickers ?? []) as Record<string, unknown>[]).slice(0, 20)"
          :key="String(item.md5)"
          class="sticker-tile"
        >
          <div class="sticker-head">
            <span class="rank-num">#{{ item.rank }}</span>
            <strong>{{ item.count }} 次</strong>
          </div>
          <div class="sticker-img-wrap">
            <img
              v-if="store.activeGroupId && !brokenThumbs[String(item.md5)]"
              :src="api.assetThumbnailUrl(store.activeGroupId, String(item.md5), 220)"
              :alt="`贴纸 #${item.rank}`"
              class="sticker-img"
              @error="brokenThumbs[String(item.md5)] = true"
            >
            <div v-else class="sticker-placeholder">
              <span>本地缺图</span>
              <small>名次保留</small>
            </div>
          </div>
          <small class="muted">{{ item.unique_users }} 人用过 · {{ String(item.md5).slice(0, 8) }}</small>
        </div>
      </div>
    </section>

    <section class="panel-grid">
      <div class="panel">
        <h3>QQ 内置表情（含超级表情 {{ faceBlock.super_face_count ?? 0 }} 次）</h3>
        <ol class="rank-list">
          <li
            v-for="item in ((faceBlock.top_faces ?? []) as Record<string, unknown>[]).slice(0, 10)"
            :key="String(item.face_id)"
            class="rank-row"
          >
            <span class="rank-num">#{{ item.rank }}</span>
            <span>{{ item.icon ?? "🙂" }} {{ item.label ?? `Face #${item.face_id}` }}</span>
            <span v-if="item.is_super" class="badge-super">超级表情</span>
            <strong class="push-right">{{ item.count }}</strong>
          </li>
        </ol>
      </div>

      <div class="panel">
        <h3>Unicode Emoji（\X 完整字形簇）与商城表情</h3>
        <div class="emoji-chips">
          <span
            v-for="em in ((emojiBlock.top_emojis ?? []) as Record<string, unknown>[]).slice(0, 16)"
            :key="String(em.cluster)"
            class="emoji-chip"
          >
            {{ em.cluster }} <strong>{{ em.count }}</strong>
          </span>
        </div>
        <h4>商城表情专辑</h4>
        <p v-if="!((marketBlock.top_albums ?? []) as unknown[]).length" class="muted">没有可识别的专辑。</p>
        <ol class="rank-list">
          <li
            v-for="alb in ((marketBlock.top_albums ?? []) as Record<string, unknown>[]).slice(0, 6)"
            :key="String(alb.tab_name)"
            class="rank-row"
          >
            <span class="rank-num">#{{ alb.rank }}</span>
            <span class="push-right-parent">{{ alb.tab_name }}</span>
            <strong>{{ alb.count }}</strong>
          </li>
        </ol>
      </div>
    </section>
  </div>
</template>

<style scoped>
.view-stack {
  display: grid;
  gap: 16px;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px;
}
.kpi-card {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.kpi-card span {
  font-size: 12px;
  color: #64748b;
}
.kpi-card strong {
  font-size: 20px;
}
.panel-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 16px;
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
h3,
h4 {
  margin: 0 0 10px;
  font-size: 15px;
}
h4 {
  margin-top: 14px;
  font-size: 13px;
  color: #475569;
}
.hint {
  font-size: 12px;
  color: #64748b;
  margin: 0 0 10px;
}
.cov-grid {
  display: grid;
  gap: 10px;
}
.cov-card {
  background: #f8fafc;
  border-radius: 10px;
  padding: 12px;
  font-size: 13px;
}
.cov-card p {
  margin: 4px 0 0;
}
.rank-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 6px;
}
.rank-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 13px;
}
.rank-num {
  width: 26px;
  color: #0f766e;
  font-weight: 700;
}
.md5 {
  flex: 1;
  font-size: 12px;
}
.muted {
  color: #64748b;
  font-size: 12px;
}
.badge-super {
  background: #ede9fe;
  color: #6d28d9;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
}
.push-right {
  margin-left: auto;
}
.push-right-parent {
  flex: 1;
}
.emoji-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.emoji-chip {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 4px 8px;
  font-size: 14px;
}
.empty {
  padding: 36px;
  text-align: center;
  color: #64748b;
}
.row-between {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.link-btn {
  border: 1px solid #0f766e;
  color: #0f766e;
  background: #f0fdfa;
  border-radius: 6px;
  padding: 4px 8px;
  font-size: 12px;
  cursor: pointer;
}
.sticker-wall {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(136px, 1fr));
  gap: 10px;
}
.sticker-tile {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  border-radius: 10px;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sticker-head {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
}
.sticker-img-wrap {
  height: 96px;
  background: #fff;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.sticker-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
.sticker-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: #94a3b8;
  font-size: 12px;
}
</style>
