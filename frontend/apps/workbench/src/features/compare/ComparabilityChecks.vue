<script setup lang="ts">
import { computed } from "vue";
import type { ComparabilityCheckDto } from "../../shared/api/client";

const props = defineProps<{
  checks: ComparabilityCheckDto[];
  labelA: string;
  labelB: string;
}>();

const LEVELS = { ok: "可比", info: "留意", warn: "注意", block: "不可比" } as const;
const notices = computed(() => props.checks.filter((c) => c.level === "warn" || c.level === "block"));
</script>

<template>
  <section class="panel" data-testid="comparability">
    <h3>可比性</h3>
    <ul v-if="notices.length" class="notices">
      <li v-for="(c, i) in notices" :key="i">
        <span class="level" :data-level="c.level">{{ LEVELS[c.level] }}</span>
        <span><strong>{{ c.label }}</strong>：{{ c.message }}（{{ c.value_a }} / {{ c.value_b }}）</span>
      </li>
    </ul>
    <p v-else class="hint">两侧没有影响比较的明显差异。</p>
    <details>
      <summary>查看全部 {{ checks.length }} 项核对</summary>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>项目</th><th>结论</th><th>{{ labelA }}</th><th>{{ labelB }}</th><th>说明</th></tr>
          </thead>
          <tbody>
            <tr v-for="(c, i) in checks" :key="i">
              <td>{{ c.label }}</td>
              <td><span class="level" :data-level="c.level">{{ LEVELS[c.level] }}</span></td>
              <td>{{ c.value_a }}</td>
              <td>{{ c.value_b }}</td>
              <td>{{ c.message }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </section>
</template>

<style scoped src="./compare.css"></style>
<style scoped>
.notices {
  display: grid;
  gap: 8px;
  margin: 0 0 10px;
  padding: 0;
  list-style: none;
  font-size: 13px;
}
.notices li {
  display: flex;
  gap: 8px;
  align-items: baseline;
}
.level {
  flex: none;
  padding: 1px 8px;
  border-radius: 999px;
  background: #dcfce7;
  color: #166534;
  font-size: 12px;
  white-space: nowrap;
}
.level[data-level="info"] {
  background: #e0f2fe;
  color: #075985;
}
.level[data-level="warn"] {
  background: #ffedd5;
  color: #9a3412;
}
.level[data-level="block"] {
  background: #fee2e2;
  color: #991b1b;
}
</style>
