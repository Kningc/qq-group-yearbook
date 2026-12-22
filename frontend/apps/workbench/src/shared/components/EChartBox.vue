<script setup lang="ts">
import * as echarts from "echarts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    option: echarts.EChartsCoreOption;
    height?: string;
  }>(),
  { height: "280px" },
);

const emit = defineEmits<{
  (e: "chartClick", params: unknown): void;
}>();

const elRef = ref<HTMLDivElement | null>(null);
let instance: echarts.ECharts | null = null;
let ro: ResizeObserver | null = null;

function hasCanvas2D(): boolean {
  try {
    const probe = document.createElement("canvas");
    return Boolean(probe.getContext && probe.getContext("2d"));
  } catch {
    return false;
  }
}

function initChart(): void {
  if (!elRef.value || !hasCanvas2D()) return;
  instance = echarts.init(elRef.value);
  instance.setOption(props.option, true);
  instance.on("click", (params) => emit("chartClick", params));
  if (typeof ResizeObserver !== "undefined") {
    ro = new ResizeObserver(() => instance?.resize());
    ro.observe(elRef.value);
  }
}

watch(
  () => props.option,
  (next) => {
    if (instance) {
      instance.setOption(next, true);
    }
  },
  { deep: true },
);

onMounted(initChart);

onBeforeUnmount(() => {
  ro?.disconnect();
  instance?.dispose();
  instance = null;
});
</script>

<template>
  <div ref="elRef" class="echart-box" :style="{ height }" />
</template>

<style scoped>
.echart-box {
  width: 100%;
}
</style>
