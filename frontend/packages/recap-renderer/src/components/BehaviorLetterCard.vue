<script setup lang="ts">
import type { BehaviorAxisItem, BehaviorCardData } from "../contracts/scene";

defineProps<{ card: BehaviorCardData }>();

/** Values at or above the group median take the left letter, so higher values sit further left. */
function position(ax: BehaviorAxisItem): number {
  const share = ax.value / Math.max(ax.median * 2, ax.value, 0.001);
  return Math.max(4, Math.min(96, 100 - share * 100));
}
const isLeft = (ax: BehaviorAxisItem) => ax.leftLabel.startsWith(ax.letter);
</script>

<template>
  <div>
    <p class="code">{{ card.code }}</p>
    <ul class="axes">
      <li v-for="ax in card.axes" :key="ax.axis">
        <h3>{{ ax.title }}<small v-if="ax.isBoundaryTie">正好在群里的中间</small></h3>
        <div class="track" aria-hidden="true"><i :style="{ left: `${position(ax)}%` }" /></div>
        <p class="ends">
          <component :is="isLeft(ax) ? 'strong' : 'span'">{{ ax.leftLabel }}</component>
          <component :is="isLeft(ax) ? 'span' : 'strong'">{{ ax.rightLabel }}</component>
        </p>
      </li>
    </ul>
    <p class="fine">中间的竖线是群友的中间水平。{{ card.disclaimer }}</p>
  </div>
</template>

<style scoped>
.code {
  margin: 0 0 16px;
  color: var(--accent);
  font-family: var(--font-heading);
  font-size: 48px;
  font-weight: 700;
  letter-spacing: 0.12em;
  line-height: 1.1;
}
.axes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 22px 32px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.axes h3 {
  margin: 0;
  font-size: 15px;
}
.axes h3 small {
  margin-left: 8px;
  color: var(--muted);
  font-size: 13px;
  font-weight: 400;
}
.track {
  position: relative;
  height: 2px;
  margin: 14px 0 12px;
  background: var(--border);
}
.track::before {
  position: absolute;
  top: -5px;
  left: 50%;
  width: 1px;
  height: 12px;
  background: var(--muted);
  content: "";
}
.track i {
  position: absolute;
  top: -6px;
  width: 14px;
  height: 14px;
  margin-left: -7px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 0 2px var(--bg);
}
.ends {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin: 0;
  color: var(--muted);
  font-size: 14px;
}
.ends strong {
  color: var(--ink);
}
.fine {
  margin: 20px 0 0;
  color: var(--muted);
  font-size: 13px;
}
</style>
