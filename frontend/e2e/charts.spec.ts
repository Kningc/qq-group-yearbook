// Only the chart types in use are bundled, so every page that has charts is opened and checked.
import { test } from "@playwright/test";
import { check, openWorkbench, startSeedServer, type SeedServer } from "./support/workbench";

let server: SeedServer;
test.beforeAll(async () => {
  server = await startSeedServer("ai_seed");
});
test.afterAll(() => server?.stop());

test("heatmap, bar, line, and pie are drawn", async ({ page }) => {
  const traffic = await openWorkbench(page, server, /CANARY_REMARK/);
  for (const [view, charts] of [
    ["概览与节奏", 2],
    ["媒体与表情", 1],
    ["话题、词库与记忆", 1],
  ] as const) {
    await page.getByRole("button", { name: new RegExp(`^${view}`) }).click();
    const boxes = page.locator(".echart-box");
    await boxes.nth(charts - 1).locator("canvas").first().waitFor();
    await page.waitForTimeout(1200); // entry animation
    await page.screenshot({ path: test.info().outputPath(`${view}.png`), fullPage: true });
    // One chart may use several canvases, so count opaque colours per chart.
    const colours = await boxes.evaluateAll((els) =>
      els.map((box) => {
        const seen = new Set<number>();
        for (const c of box.querySelectorAll("canvas")) {
          const { data } = c.getContext("2d")!.getImageData(0, 0, c.width, c.height);
          for (let i = 0; i < data.length; i += 4)
            if (data[i + 3] === 255) seen.add((data[i] << 16) | (data[i + 1] << 8) | data[i + 2]);
        }
        return seen.size;
      }),
    );
    check(`${view}: every chart is painted (${colours.join()})`, colours.every((n) => n > 5));
  }
  check(`no page errors ${traffic.problems.join("; ")}`, traffic.problems.length === 0);
});
