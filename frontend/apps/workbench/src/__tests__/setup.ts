/** The same plugins as the app, with a router whose pages are empty so that no page loads another. */
import { VueQueryPlugin } from "@tanstack/vue-query";
import { config, enableAutoUnmount } from "@vue/test-utils";
import ElementPlus from "element-plus";
import zhCn from "element-plus/es/locale/lang/zh-cn";
import { afterEach, beforeEach, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { PAGES } from "../app/pages";
import { api } from "../shared/api/client";
import { queryClient } from "../shared/api/queryClient";

export const router = createRouter({
  history: createMemoryHistory(),
  routes: PAGES.map((p) => ({
    path: p.id === "overview" ? "/" : `/${p.id}`,
    name: p.id,
    component: { template: "<div />" },
  })),
});

config.global.plugins = [router, [VueQueryPlugin, { queryClient }], [ElementPlus, { locale: zhCn }]];

beforeEach(async () => {
  await router.push("/");
  // Every page looks for AI words. By default there are none, and AI is off.
  vi.spyOn(api, "listAiNotes").mockResolvedValue([]);
  vi.spyOn(api, "listAiImages").mockResolvedValue([]);
  vi.spyOn(api, "listOpenAiJobs").mockResolvedValue([]);
  vi.spyOn(api, "getAiConfig").mockResolvedValue({
    enabled: false,
    max_budget_tokens: 300_000,
    tone: "roast",
    slots: [],
  });
  vi.spyOn(api, "getAiGrant").mockResolvedValue({ granted: false, max_tokens: 0, created_at_ms: 0 });
});
afterEach(() => {
  queryClient.clear();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});
// Registered last so that it runs first: a page left mounted would call the API without its mocks.
enableAutoUnmount(afterEach);
