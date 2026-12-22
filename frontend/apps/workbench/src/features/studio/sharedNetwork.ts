import cytoscape from "cytoscape";
import type { PlanNetworkResponse } from "../../shared/api/client";
import { NETWORK_STYLE, networkLayout, nodeSize, tieStrength } from "../../shared/charts/network";
import { SERIES } from "../../shared/charts/theme";

export type SharedNetworkLayer = "merged" | "at" | "reply" | "mutual" | "repeat";

interface Node {
  member_key: string;
  weighted_in_degree?: number;
  weighted_out_degree?: number;
}
interface Edge {
  source: string;
  target: string;
  weight: number;
}

/** Draw a plan's network for sharing: hidden members never appear, and names follow the plan. */
export async function drawSharedNetwork(net: PlanNetworkResponse, anonymous: boolean): Promise<Blob> {
  const members = net.members ?? {};
  const visible = (key: string) => !members[key]?.hide_in_share;
  const nodes = ((net.nodes ?? []) as unknown as Node[]).filter((n) => visible(n.member_key));
  const edges = ((net.view_edges ?? []) as unknown as Edge[]).filter(
    (e) => visible(e.source) && visible(e.target),
  );
  const volume = (n: Node) => (n.weighted_in_degree ?? 0) + (n.weighted_out_degree ?? 0);
  const maxVolume = Math.max(1, ...nodes.map(volume));
  const maxWeight = Math.max(0, ...edges.map((e) => e.weight));
  const codeName = (i: number) => `成员#${String(i + 1).padStart(2, "0")}`;

  const host = document.createElement("div");
  host.style.cssText = "position:fixed;left:-9999px;top:0;width:1200px;height:900px;";
  document.body.appendChild(host);
  try {
    const cy = cytoscape({
      container: host,
      elements: [
        ...nodes.map((n, i) => ({
          data: {
            id: n.member_key,
            label: anonymous ? codeName(i) : (members[n.member_key]?.display_name ?? codeName(i)),
            color: SERIES[0],
            size: nodeSize(volume(n), maxVolume),
          },
        })),
        ...edges.map((e, i) => ({
          data: {
            id: `e_${i}`,
            source: e.source,
            target: e.target,
            strength: tieStrength(e.weight, maxWeight),
            arrow: "triangle",
          },
        })),
      ],
      style: NETWORK_STYLE,
      layout: networkLayout("cose"),
    });
    const blob = await cy.png({ full: true, scale: 3, bg: "#ffffff", output: "blob-promise" });
    cy.destroy();
    return blob;
  } catch {
    throw new Error("这个浏览器画不出关系图，请换用 Chrome、Edge 或 Safari 再试");
  } finally {
    host.remove();
  }
}
