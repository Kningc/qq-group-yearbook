<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { init, type ChartOption, type ECharts } from "../charts/echarts";

const props = withDefaults(
  defineProps<{
    option: ChartOption;
    height?: string;
    /** What the chart shows, for people who cannot see it. */
    label?: string;
  }>(),
  { height: "280px", label: undefined },
);

const emit = defineEmits<{
  (e: "chartClick", params: unknown): void;
}>();

const elRef = ref<HTMLDivElement | null>(null);
let instance: ECharts | null = null;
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
  instance = init(elRef.value);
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
  <div ref="elRef" class="echart-box" :style="{ height }" :role="label ? 'img' : undefined" :aria-label="label" />
</template>

<style scoped>
.echart-box {
  width: 100%;
}
</style>
