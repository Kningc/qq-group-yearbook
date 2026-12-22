<script setup lang="ts">
import type { StickerWallItem } from "../contracts/scene";

defineProps<{
  stickers: StickerWallItem[];
}>();
</script>

<template>
  <div v-if="stickers.length" class="sticker-grid">
    <div v-for="(st, idx) in stickers" :key="`${st.md5}-${idx}`" class="sticker-tile">
      <div class="sticker-frame">
        <img
          v-if="st.dataUri"
          :src="st.dataUri"
          :alt="`热门贴纸 #${st.rank ?? idx + 1}`"
          class="sticker-img"
        >
        <div v-else class="sticker-placeholder">
          <span class="ph-rank">#{{ st.rank ?? idx + 1 }}</span>
          <small>缺图占位</small>
        </div>
      </div>
      <div class="sticker-meta">
        <strong>#{{ st.rank ?? idx + 1 }} · {{ st.count }} 次</strong>
        <span v-if="st.uniqueUsers">{{ st.uniqueUsers }} 人使用</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sticker-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(118px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.sticker-tile {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sticker-frame {
  aspect-ratio: 1 / 1;
  border-radius: 8px;
  background: var(--surface);
  border: 1px dashed var(--border);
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
  gap: 2px;
  color: var(--muted);
}
.ph-rank {
  font-size: 16px;
  font-weight: 700;
  color: var(--accent);
}
.sticker-meta {
  display: flex;
  flex-direction: column;
  font-size: 11px;
  line-height: 1.35;
}
.sticker-meta strong {
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.sticker-meta span {
  color: var(--muted);
}
</style>
