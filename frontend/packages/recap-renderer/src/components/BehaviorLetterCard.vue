<script setup lang="ts">
import type { BehaviorCardData } from "../contracts/scene";

defineProps<{
  card: BehaviorCardData;
}>();

function barRatio(val: number, med: number): number {
  const denom = Math.max(med * 2, val, 0.001);
  return Math.max(8, Math.min(96, Math.round((val / denom) * 100)));
}
</script>

<template>
  <div class="beh-card">
    <div class="beh-hero">
      <div>
        <span class="beh-kicker">群聊互动偏好趣味名片（非心理测评）</span>
        <strong class="beh-code">{{ card.code }}</strong>
      </div>
      <span v-if="card.hasBoundaryTie" class="beh-tie">含中位边界并列</span>
    </div>

    <div class="beh-axes">
      <div v-for="ax in card.axes" :key="ax.axis" class="beh-axis">
        <div class="beh-axis__top">
          <strong>{{ ax.title }} · {{ ax.letter }}</strong>
          <span>本人 {{ ax.value }} / 群中位 {{ ax.median }}</span>
        </div>
        <div class="beh-track">
          <div class="beh-fill" :style="{ width: `${barRatio(ax.value, ax.median)}%` }" />
          <span class="beh-mid" title="群内中位数分界" />
        </div>
        <div class="beh-axis__labels">
          <span>{{ ax.leftLabel }}</span>
          <span>{{ ax.rightLabel }}</span>
        </div>
      </div>
    </div>

    <p class="beh-disclaimer">{{ card.disclaimer }}</p>
  </div>
</template>

<style scoped>
.beh-card {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
}
.beh-hero {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}
.beh-kicker {
  display: block;
  font-size: 11px;
  color: var(--muted);
}
.beh-code {
  font-size: 32px;
  letter-spacing: 0.14em;
  color: var(--accent);
  font-family: var(--font-heading);
}
.beh-tie {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--badge-bg);
  color: var(--badge-text);
}
.beh-axes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
}
.beh-axis {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
}
.beh-axis__top {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  margin-bottom: 6px;
}
.beh-axis__top span {
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.beh-track {
  position: relative;
  height: 8px;
  border-radius: 999px;
  background: var(--surface-alt);
  overflow: hidden;
  margin-bottom: 6px;
}
.beh-fill {
  height: 100%;
  background: var(--accent);
  border-radius: 999px;
}
.beh-mid {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 50%;
  width: 2px;
  background: var(--accent-secondary);
}
.beh-axis__labels {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--muted);
}
.beh-disclaimer {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--muted);
}
</style>
