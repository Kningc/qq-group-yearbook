<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { ElMessage } from "element-plus";
import { computed } from "vue";
import { api } from "../../shared/api/client";
import { useAiStore } from "../../stores/ai";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import PageSection from "../../shared/components/PageSection.vue";
import RankList from "../../shared/components/RankList.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import StickerImage from "../../shared/components/StickerImage.vue";
import { errorText, formatNumber, formatPercent } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

interface Media {
  photo_elem_count: number;
  sticker_elem_count: number;
  video: { count: number };
  audio: { count: number };
  cards: { count: number };
  forward: { pack_count: number };
  file: { count: number };
}
interface Emotes {
  sticker_count: number;
  qq_face_count: number;
  market_face_count: number;
  unicode_emoji_count: number;
  face: { top_faces: { rank: number; face_id: string; label: string | null; icon: string | null; count: number }[] };
  market: { top_albums: { rank: number; tab_name: string; count: number }[] };
  pack: { top_stickers: { rank: number; md5: string; count: number; unique_users: number }[] };
  emoji: { top_emojis: { rank: number; cluster: string; count: number }[] };
}
interface Coverage {
  send_hit: number;
  send_total: number;
  send_coverage_rate: number;
  unique_md5_hit: number;
  unique_md5_total: number;
}

const store = useWorkbenchStore();
const data = <T,>(id: string) => computed(() => (store.metrics[id]?.data ?? null) as T | null);
const media = data<Media>("media.overview");
const emotes = data<Emotes>("emote.overview");
const assets = data<{ sticker: Coverage; photo: Coverage }>("qa.local_assets");
const waiting = computed(() => !media.value && store.loading);

const kinds = computed(() => {
  const e = emotes.value;
  if (!e) return [];
  return [
    { name: "贴纸", count: e.sticker_count },
    { name: "QQ 表情", count: e.qq_face_count },
    { name: "Emoji", count: e.unicode_emoji_count },
    { name: "商城表情", count: e.market_face_count },
  ].sort((a, b) => b.count - a.count);
});
const allEmotes = computed(() => kinds.value.reduce((sum, k) => sum + k.count, 0));
const files = computed(() => {
  const a = assets.value;
  if (!a) return [];
  return [
    { name: "贴纸", ...a.sticker },
    { name: "图片", ...a.photo },
  ];
});

const ai = useAiStore();
const images = useQuery({
  queryKey: computed(() => ["ai-images", store.activeDatasetId] as const),
  queryFn: ({ queryKey: [, dataset] }) => api.listAiImages(dataset as string),
  enabled: computed(() => Boolean(store.activeDatasetId)),
});
const told = computed(() => new Map((images.data.value ?? []).map((i) => [i.md5, i])));
/** Shown here, on this computer, and without a caption so far. */
const untold = computed(() =>
  (emotes.value?.pack.top_stickers ?? [])
    .map((s) => told.value.get(s.md5.toLowerCase()))
    .filter((i) => i && i.has_local && !i.caption)
    .map((i) => i!.md5)
    .slice(0, 60),
);

async function clearThumbnails(): Promise<void> {
  try {
    const res = await api.clearThumbnailCache();
    ElMessage.success(`已清理 ${res.removed_files} 张缩略图，释放 ${(res.freed_bytes / 1024).toFixed(0)} KB`);
  } catch (err) {
    ElMessage.error(errorText(err));
  }
}
</script>

<template>
  <div class="page-stack">
    <StatRow dense>
      <StatTile label="图片" :value="formatNumber(media?.photo_elem_count ?? 0)" :loading="waiting" />
      <StatTile label="贴纸" :value="formatNumber(media?.sticker_elem_count ?? 0)" :loading="waiting" />
      <StatTile label="视频" :value="formatNumber(media?.video.count ?? 0)" :loading="waiting" />
      <StatTile label="语音" :value="formatNumber(media?.audio.count ?? 0)" :loading="waiting" />
      <StatTile label="文件" :value="formatNumber(media?.file.count ?? 0)" :loading="waiting" />
      <StatTile label="卡片分享" :value="formatNumber(media?.cards.count ?? 0)" :loading="waiting" />
      <StatTile label="合并转发" :value="formatNumber(media?.forward.pack_count ?? 0)" :loading="waiting" />
    </StatRow>

    <template v-if="emotes">
      <PageSection title="最常用的贴纸" note="同一张图合并计算。本地没有图片的仍然保留名次。">
        <template v-if="untold.length" #actions>
          <el-button
            :loading="ai.starting || ai.isWriting('image')"
            @click="ai.generate({ kind: 'image', targets: untold })"
          >
            让 AI 看图写说明（{{ untold.length }} 张）
          </el-button>
        </template>
        <ol v-if="emotes.pack.top_stickers.length" class="wall">
          <li v-for="s in emotes.pack.top_stickers" :key="s.md5">
            <StickerImage :md5="s.md5" :alt="`第 ${s.rank} 名的贴纸`" :size="128" />
            <span><strong>{{ s.rank }}</strong> {{ formatNumber(s.count) }} 次</span>
            <span class="note">{{ s.unique_users }} 人用过</span>
            <template v-if="told.get(s.md5.toLowerCase())?.caption">
              <span class="tag">{{ told.get(s.md5.toLowerCase())?.meme_tag }}</span>
              <span class="note">{{ told.get(s.md5.toLowerCase())?.caption }}</span>
            </template>
          </li>
        </ol>
        <p v-else class="note">这个范围内没有贴纸。</p>
      </PageSection>

      <div class="columns">
        <PageSection title="大家用哪种表情">
          <RankList
            :id="(k) => k.name"
            :items="kinds"
            :value="(k) => k.count"
            :text="(k) => `${formatNumber(k.count)}（${formatPercent(k.count / Math.max(1, allEmotes), 0)}）`"
          >
            <template #default="{ item }">{{ item.name }}</template>
          </RankList>
        </PageSection>

        <PageSection title="QQ 表情">
          <RankList
            v-if="emotes.face.top_faces.length"
            :id="(f) => f.face_id"
            :items="emotes.face.top_faces.slice(0, 10)"
            :rank="(f) => f.rank"
            :value="(f) => f.count"
          >
            <template #default="{ item }">{{ item.icon ?? "" }} {{ item.label ?? `表情 ${item.face_id}` }}</template>
          </RankList>
          <p v-else class="note">这个范围内没有 QQ 表情。</p>
        </PageSection>

        <PageSection title="Emoji">
          <RankList
            v-if="emotes.emoji.top_emojis.length"
            :id="(e) => e.cluster"
            :items="emotes.emoji.top_emojis.slice(0, 10)"
            :rank="(e) => e.rank"
            :value="(e) => e.count"
          >
            <template #default="{ item }"><span class="emoji">{{ item.cluster }}</span></template>
          </RankList>
          <p v-else class="note">这个范围内没有 Emoji。</p>
        </PageSection>

        <PageSection v-if="emotes.market.top_albums.length" title="商城表情专辑">
          <RankList
            :id="(a) => a.tab_name"
            :items="emotes.market.top_albums.slice(0, 10)"
            :rank="(a) => a.rank"
            :value="(a) => a.count"
          >
            <template #default="{ item }">{{ item.tab_name }}</template>
          </RankList>
        </PageSection>
      </div>
    </template>
    <el-skeleton v-else-if="waiting" animated :rows="8" />
    <AvailabilityState v-else status="NOT_COMPUTED" />

    <PageSection
      v-if="files.length"
      title="图片文件齐不齐"
      note="图片存在导出目录里。缺少文件只影响能不能看到图，不影响上面的次数和名次。"
    >
      <template #actions><el-button @click="clearThumbnails">清理缩略图缓存</el-button></template>
      <el-table :data="files" row-key="name">
        <el-table-column prop="name" label="类型" min-width="80" />
        <el-table-column label="发送次数中能看到图的" align="right" min-width="180">
          <template #default="{ row }">
            {{ formatNumber(row.send_hit) }} / {{ formatNumber(row.send_total) }}（{{ formatPercent(row.send_coverage_rate) }}）
          </template>
        </el-table-column>
        <el-table-column label="不重复的图片" align="right" min-width="140">
          <template #default="{ row }">{{ formatNumber(row.unique_md5_hit) }} / {{ formatNumber(row.unique_md5_total) }}</template>
        </el-table-column>
      </el-table>
    </PageSection>
  </div>
</template>

<style scoped>
.wall {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(128px, 1fr));
  gap: 22px 16px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.wall li {
  display: grid;
  min-width: 0;
}
.wall strong {
  margin-right: 4px;
}
.wall .sticker {
  margin-bottom: 6px;
}
.tag {
  margin-top: 4px;
}
.emoji {
  font-size: 18px;
}
</style>
