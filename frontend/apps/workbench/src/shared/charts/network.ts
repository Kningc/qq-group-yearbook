/** The look and layout shared by the network page and the picture made for sharing. */
import type { LayoutOptions, StylesheetJson } from "cytoscape";
import { EDGE, INK } from "./theme";

/** Area follows interaction volume, relative to the busiest member so that sizes stay distinct. */
export function nodeSize(volume: number, maxVolume: number): number {
  return 16 + 38 * Math.sqrt(volume / Math.max(1, maxVolume));
}

export function networkLayout(name: string): LayoutOptions {
  if (name !== "cose") return { name, animate: false } as LayoutOptions;
  return {
    name: "cose",
    animate: false,
    // The defaults pull a well connected group into one overlapping heap.
    nodeRepulsion: () => 90_000,
    idealEdgeLength: () => 70,
    edgeElasticity: () => 120,
    nodeOverlap: 40,
    gravity: 1.2,
    numIter: 2_000,
    padding: 24,
    nodeDimensionsIncludeLabels: true,
  };
}

/** Square root keeps weak ties visible next to very strong ones. */
export function tieStrength(weight: number, maxWeight: number): number {
  return Math.sqrt(weight / (maxWeight || 1));
}

/** Elements need `label`, `color`, and `size` on nodes, `strength` and `arrow` on edges. */
export const NETWORK_STYLE: StylesheetJson = [
  {
    selector: "node",
    style: {
      label: "data(label)",
      "background-color": "data(color)",
      "border-width": 2,
      "border-color": "#ffffff",
      width: "data(size)",
      height: "data(size)",
      "font-size": 13,
      color: INK,
      "text-valign": "bottom",
      "text-margin-y": 4,
      "text-outline-color": "#ffffff",
      "text-outline-width": 2.5,
    },
  },
  {
    selector: "edge",
    style: {
      width: "mapData(strength, 0, 1, 0.6, 8)",
      // Weak ties stay in the background so the strong ones can be followed.
      "line-opacity": "mapData(strength, 0, 1, 0.14, 0.75)" as unknown as number,
      "line-color": EDGE,
      "target-arrow-color": EDGE,
      "target-arrow-shape": "data(arrow)" as "triangle" | "none",
      "arrow-scale": 0.8,
      "curve-style": "bezier",
    },
  },
];
