<script setup lang="ts">
import type { StickerWallItem } from "../contracts/scene";

defineProps<{ stickers: StickerWallItem[] }>();
</script>

<template>
  <ol v-if="stickers.length" class="stickers">
    <li v-for="(st, idx) in stickers" :key="`${st.md5}-${idx}`">
      <img v-if="st.dataUri" class="sticker-img" :src="st.dataUri" :alt="`第 ${st.rank ?? idx + 1} 名的表情包`">
      <span v-else class="blank">没有图片</span>
      <strong>{{ st.count.toLocaleString() }} 次</strong>
      <small v-if="st.uniqueUsers">{{ st.uniqueUsers }} 人用过</small>
    </li>
  </ol>
</template>

<style scoped>
.stickers {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(92px, 1fr));
  gap: 18px 14px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.stickers li {
  display: flex;
  flex-direction: column;
  break-inside: avoid;
  line-height: 1.4;
}
.sticker-img,
.blank {
  width: 100%;
  aspect-ratio: 1;
  margin-bottom: 6px;
  border-radius: 8px;
}
.sticker-img {
  object-fit: contain;
}
.blank {
  display: grid;
  place-items: center;
  background: var(--surface-alt);
  color: var(--muted);
  font-size: 13px;
}
.stickers strong {
  font-variant-numeric: tabular-nums;
}
.stickers small {
  color: var(--muted);
  font-size: 13px;
}
</style>
