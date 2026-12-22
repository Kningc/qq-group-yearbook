import { SceneRenderer, type SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { createApp, h } from "vue";

declare global {
  interface Window {
    __RECAP_DATA__?: SceneBundle;
  }
}

const fallbackBundle: SceneBundle = {
  schemaVersion: "2.0.0",
  themeId: "yearbook",
  groupTitle: "离线回顾预览",
  periodLabel: "等待注入 SceneBundle",
  periodBadge: "阶段回顾",
  frozen: true,
  cards: [],
};

function loadInjectedBundle(): SceneBundle {
  const el = document.getElementById("recap-data");
  if (el && el.textContent) {
    try {
      return JSON.parse(el.textContent) as SceneBundle;
    } catch {
      return fallbackBundle;
    }
  }
  return window.__RECAP_DATA__ ?? fallbackBundle;
}

const bundle = loadInjectedBundle();
createApp({
  render: () =>
    h(SceneRenderer, {
      bundle,
      allowThemeSwitch: true,
      allowViewSwitch: true,
    }),
}).mount("#app");
