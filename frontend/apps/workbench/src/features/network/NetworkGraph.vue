<script lang="ts">
export interface GraphNode {
  member_key: string;
  weighted_in_degree: number;
  weighted_out_degree: number;
  pagerank: number;
  betweenness: number;
  community_id: number | null;
  is_isolated: boolean;
}
export interface GraphEdge {
  source: string;
  target: string;
  weight: number;
  directed?: boolean;
}
</script>

<script setup lang="ts">
import cytoscape, { type Core } from "cytoscape";
import { ElMessage } from "element-plus";
import { onBeforeUnmount, onMounted, useTemplateRef, watch } from "vue";
import { NETWORK_STYLE, networkLayout, nodeSize, tieStrength } from "../../shared/charts/network";
import { SERIES } from "../../shared/charts/theme";

const props = defineProps<{
  nodes: GraphNode[];
  edges: GraphEdge[];
  layout: string;
  name: (key: string) => string;
  color: (community: number | null) => string;
}>();
const emit = defineEmits<{ (e: "pair", a: string, b: string): void }>();

const host = useTemplateRef<HTMLElement>("host");
let cy: Core | null = null;

function draw(): void {
  cy?.destroy();
  cy = null;
  if (!host.value || !props.nodes.length) return;
  const volume = (n: GraphNode) => n.weighted_in_degree + n.weighted_out_degree;
  const maxVolume = Math.max(1, ...props.nodes.map(volume));
  const maxWeight = Math.max(0, ...props.edges.map((e) => e.weight));
  try {
    cy = cytoscape({
      container: host.value,
      minZoom: 0.3,
      maxZoom: 3,
      userZoomingEnabled: true,
      wheelSensitivity: 0.2,
      elements: [
        ...props.nodes.map((n) => ({
          data: {
            id: n.member_key,
            label: props.name(n.member_key),
            color: props.color(n.community_id),
            size: nodeSize(volume(n), maxVolume),
          },
        })),
        ...props.edges.map((e, i) => ({
          data: {
            id: `e_${i}`,
            source: e.source,
            target: e.target,
            strength: tieStrength(e.weight, maxWeight),
            arrow: e.directed === false ? "none" : "triangle",
          },
        })),
      ],
      style: [
        ...NETWORK_STYLE,
        { selector: ".faded", style: { opacity: 0.1 } },
        {
          selector: "edge.near",
          style: { "line-opacity": 0.85, "line-color": SERIES[0], "target-arrow-color": SERIES[0] },
        },
      ],
      layout: networkLayout(props.layout),
    });
  } catch {
    // No canvas, as in the test environment: the tables below carry the same facts.
    return;
  }
  const graph = cy;
  graph.on("tap", (event) => {
    graph.elements().removeClass("faded near");
    if (event.target === graph) return;
    if (event.target.isEdge()) {
      emit("pair", String(event.target.data("source")), String(event.target.data("target")));
      return;
    }
    const near = event.target.closedNeighborhood();
    graph.elements().difference(near).addClass("faded");
    near.edges().addClass("near");
  });
}

function savePng(filename: string): void {
  if (!cy) {
    ElMessage.error("这个浏览器画不出关系图，没有生成图片。");
    return;
  }
  const link = document.createElement("a");
  link.href = cy.png({ full: true, scale: 3, bg: "#ffffff" });
  link.download = filename;
  link.click();
  ElMessage.success(`已保存 ${filename}`);
}
defineExpose({ savePng });

onMounted(draw);
watch(() => [props.nodes, props.edges, props.layout], draw);
onBeforeUnmount(() => cy?.destroy());
</script>

<template>
  <div ref="host" class="graph" role="img" aria-label="互动关系图，同样的数据见下方表格" />
</template>

<style scoped>
.graph {
  width: 100%;
  height: min(640px, 76vh);
  border: 1px solid var(--line);
  border-radius: 8px;
}
</style>
