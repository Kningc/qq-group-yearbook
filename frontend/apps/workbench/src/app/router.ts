import { createRouter, createWebHashHistory, type RouterHistory } from "vue-router";
import { PAGES } from "./pages";

/** Hash addresses work from any static host, so refresh and back need no server support. */
export function createAppRouter(history: RouterHistory = createWebHashHistory()) {
  return createRouter({
    history,
    routes: [
      ...PAGES.map((p) => ({ path: `/${p.id}`, name: p.id, component: p.load })),
      { path: "/:rest(.*)*", redirect: "/overview" },
    ],
    scrollBehavior: (to, from, saved) => saved ?? (to.name === from.name ? undefined : { top: 0 }),
  });
}
