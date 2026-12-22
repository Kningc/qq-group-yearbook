/** Node sizes and layouts shared by the network page and the PNG export. */
import type { LayoutOptions } from "cytoscape";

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
