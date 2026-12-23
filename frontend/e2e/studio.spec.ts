// Switches and choices inside a report: preview before saving, persistence, personal pages, export.
import { expect, test, type Page } from "@playwright/test";
import { check, checkNoSidewaysScroll, goTo, openWorkbench, startSeedServer, type SeedServer } from "./support/workbench";

let server: SeedServer;
test.beforeAll(async () => {
  server = await startSeedServer("studio_seed");
});
test.afterAll(() => server?.stop());

const flip = (page: Page, label: string) =>
  page.locator(".el-switch", { has: page.getByRole("switch", { name: `显示“${label}”`, exact: true }) }).click();

test("parts are switched, content is chosen, and the report follows", async ({ page }) => {
  const traffic = await openWorkbench(page, server, /REMARK_CANARY/);
  const editor = page.getByRole("complementary", { name: "编排" });
  const preview = page.locator(".preview-canvas");
  const shot = (name: string) => page.screenshot({ path: test.info().outputPath(`${name}.png`) });
  await goTo(page, "回顾工坊");

  // One part of a chapter goes away in the preview before anything is saved.
  const rhythm = preview.locator("#chapter-time-rhythm");
  await expect(rhythm.locator(".lead")).toHaveCount(1);
  await editor.getByRole("button", { name: "什么时候最热闹" }).click();
  await flip(page, "开头那句话");
  await expect(rhythm.locator(".lead")).toHaveCount(0);
  await expect(page.getByText("还没保存").first()).toBeVisible();
  await shot("1-parts");

  await expect(preview.locator(".contents")).toHaveCount(1);
  await flip(page, "目录");
  await expect(preview.locator(".contents")).toHaveCount(0);

  // Choose stickers: the selection, the preview, and the pictures agree.
  await editor.getByRole("button", { name: "最爱用的表情" }).click();
  await editor.getByRole("button", { name: /^表情包/ }).click();
  const chosen = editor.getByTestId("selected").getByRole("button");
  const wall = preview.locator("#chapter-emotes-stickers .stickers li");
  await expect(chosen).toHaveCount(await wall.count());
  await editor.getByRole("button", { name: "清空" }).click();
  await expect(wall).toHaveCount(0);
  await editor.getByTestId("candidates").getByRole("button").last().click();
  await expect(chosen).toHaveCount(1);
  await expect(wall).toHaveCount(1);
  await shot("2-picker");
  await editor.getByRole("button", { name: "返回" }).click();

  // Personal pages: a switch counts for everyone.
  await page.locator(".el-segmented__item", { hasText: "个人" }).click();
  await expect(preview.locator("#chapter-personal-rhythm")).toHaveCount(1);
  await flip(page, "什么时候在群里");
  await expect(preview.locator("#chapter-personal-rhythm")).toHaveCount(0);
  await shot("3-personal");

  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByText("已保存").waitFor();
  await page.reload();
  await expect(wall).toHaveCount(1);
  await expect(rhythm.locator(".lead")).toHaveCount(0);
  await expect(preview.locator(".contents")).toHaveCount(0);
  await expect(page.getByText("有改动没保存")).toHaveCount(0);

  await page.setViewportSize({ width: 900, height: 900 });
  await checkNoSidewaysScroll(page);
  check(`no page errors ${traffic.problems.join("; ")}`, traffic.problems.length === 0);
  check(`no failed requests ${traffic.badResponses.join("; ")}`, traffic.badResponses.length === 0);
});
