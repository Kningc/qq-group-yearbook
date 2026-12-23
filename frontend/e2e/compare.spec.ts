// Merged imports, conflict audit, export times, two-period and cross-group comparison, deletion.
import { test, type Locator, type Page } from "@playwright/test";
import { check, checkNoSidewaysScroll, goTo, openWorkbench, startSeedServer, type SeedServer } from "./support/workbench";

let server: SeedServer;
test.beforeAll(async () => {
  server = await startSeedServer("compare_seed");
});
test.afterAll(() => server?.stop());

test("an export is found by browsing and imported", async ({ page }) => {
  const traffic = await openWorkbench(page, server, /REMARK_CANARY/);
  await goTo(page, "导入与数据集");
  await page.getByLabel("导出位置").fill(server.workDir);
  await page.getByRole("button", { name: "浏览…" }).click();
  const picker = page.getByRole("dialog", { name: "选择导出文件" });
  await picker.getByRole("button", { name: /export_20251221_120000/ }).click();
  await page.getByTestId("probe").waitFor();
  check("the picked path is filled in", (await page.getByLabel("导出位置").inputValue()).endsWith("export_20251221_120000"));
  check("probing worked", (await page.getByTestId("probe").innerText()).includes("另一个合成群"));
  check(`no page errors ${traffic.problems.join("; ")}`, traffic.problems.length === 0);
});

test("history, comparison, and deletion", async ({ page }) => {
  const btn = (name: string, scope: Page | Locator = page) => scope.getByRole("button", { name, exact: true });
  const shot = (name: string) =>
    page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
  const num = async (locator: Locator) => Number((await locator.innerText()).replace(/[^\d]/g, ""));

  const traffic = await openWorkbench(page, server, /REMARK_CANARY/);
  await goTo(page, "导入与数据集");
  await page.locator(".el-segmented__item", { hasText: "合成测试群" }).click();
  const builder = page.getByTestId("merge-builder");
  await builder.locator(".picks .el-checkbox").nth(1).waitFor();
  check("only same-group imports are offered", (await builder.locator(".picks .el-checkbox").count()) === 2);

  // Merged dataset
  for (const box of await builder.locator(".picks .el-checkbox").all()) await box.click();
  const funnel = builder.getByTestId("merge-preview").locator(".stat__value");
  await funnel.first().waitFor();
  await page.waitForFunction(
    () => document.querySelector('[data-testid="merge-preview"] .stat__value')?.textContent?.trim() === "360",
  );
  check(
    "six-layer funnel is exact",
    (await funnel.allInnerTexts()).join() === "360,360,120,240,239,239",
  );
  await builder.getByLabel("数据集名称").fill("合并记录");
  await shot("1-merge-builder");
  await builder.getByRole("button", { name: /创建数据集/ }).click();
  await page.getByText("已创建数据集“合并记录”").waitFor();
  check("merged dataset created", true);

  // Conflict audit
  await btn("查看差异").click();
  const audit = page.getByRole("dialog", { name: "导入差异" });
  await audit.getByText("[已撤回]").waitFor();
  check("audit shows the effective version", (await audit.locator(".variant--active").count()) === 1);
  await audit.getByRole("tab", { name: /名片和头衔/ }).click();
  await audit.getByText("旧名片头衔").waitFor();
  await shot("2-conflict-audit");
  await page.keyboard.press("Escape");
  await audit.waitFor({ state: "hidden" });

  // Observations degrade until both export times are confirmed
  await goTo(page, "对比");
  await page.getByRole("tab", { name: "名片与头衔的变化" }).click();
  const obs = page.getByTestId("observations");
  await obs.getByRole("heading", { name: /不分先后/ }).waitFor();
  check("untrusted times give unordered snapshots", !(await obs.innerText()).includes("→"));
  await btn("去确认导出时间", obs).click();
  for (let i = 0; i < 2; i += 1) {
    await btn("确认时间").first().click();
    const dialog = page.getByRole("dialog", { name: "确认导出时间" });
    if (i === 0) await shot("3-export-time");
    await btn("确认导出时间", dialog).click();
    await dialog.waitFor({ state: "detached" });
    await page.waitForFunction(
      (n) => document.querySelectorAll('[data-testid="imports"] [data-confidence="high"]').length === n,
      i + 1,
    );
  }
  await goTo(page, "对比");
  await page.getByRole("tab", { name: "名片与头衔的变化" }).click();
  await obs.getByText("旧名片 → 新名片").first().waitFor();
  check("confirmed times give an ordered trail", true);
  await shot("4-observations");

  // Two-period comparison with error recovery and exact drilldown
  traffic.failNext = "/api/compare/periods";
  await page.getByRole("tab", { name: "两个时段" }).click();
  await page.getByRole("alert").getByText("合成故障").waitFor();
  await btn("重试", page.getByRole("alert")).click();
  const waterfall = page.getByTestId("waterfall");
  await waterfall.waitFor();
  check("comparison recovers after a failed request", true);
  const labels = await waterfall
    .locator("[data-bar]")
    .evaluateAll((els) => els.map((e) => (e.getAttribute("aria-label") ?? "").split("：")[1].replace("\u2212", "-").replace(/[+,]/g, "")));
  const [a, c, l, n, b] = labels.map(Number);
  check(`waterfall closes exactly (${labels.join(" ")})`, a + c + l + n === b && l < 0 && n > 0);
  await waterfall.locator('[data-bar="new"]').click();
  const contributors = page.getByTestId("contributors");
  await contributors.getByText("测试丁").waitFor();
  check("canvas charts are drawn", (await page.locator(".echart-box canvas").count()) >= 2);
  await shot("5-periods");
  const drawer = page.locator(".message-drawer");
  const cells = [
    contributors.locator(".evidence").first(),
    page.getByTestId("topics").locator(".evidence").first(),
    page.getByTestId("network").locator(".evidence").first(),
  ];
  for (const cell of cells) {
    const expected = await num(cell);
    await cell.click();
    await drawer.locator(".message").first().waitFor();
    const sub = await drawer.locator(".message-drawer__count").innerText();
    check(`drilldown total equals ${expected}`, sub.startsWith(`共 ${expected} 条`));
    await page.keyboard.press("Escape");
    await drawer.waitFor({ state: "hidden" });
  }
  await page.locator(".el-segmented__item", { hasText: "人均发言" }).click();
  check("per-capita decomposition renders", (await waterfall.locator("[data-bar]").count()) === 5);
  check("months without a complete neighbour are disabled", await page.getByRole("radio", { name: "相邻两个月" }).isDisabled());
  await page.locator(".el-radio-button", { hasText: "自己选" }).click();
  const dates = page.locator("form .el-range-input");
  for (const [i, v] of ["2025-01-01", "2025-01-05", "2025-10-10", "2025-10-20"].entries()) {
    await dates.nth(i).fill(v);
    if (i % 2) await dates.nth(i).press("Enter");
  }
  await btn("开始对比").click();
  await page.getByTestId("explanation").getByText("当前范围不适用").waitFor();
  check("empty baseline shows no percentage", (await page.getByText("前一段为 0，不计算").count()) > 0);
  check("empty baseline draws no waterfall", (await waterfall.count()) === 0);

  // Cross-group comparison
  await page.getByRole("tab", { name: "两个群" }).click();
  await page.getByTestId("sides").getByText("两个不同的群").waitFor();
  const text = await page.locator("main").innerText();
  check("isolation notice is visible", text.includes("成员互相隔离"));
  check("no member name reaches the cross-group page", !/测试[乙丙丁]|[新旧]名片/.test(text));
  check("no drilldown on the cross-group page", (await page.locator(".evidence").count()) === 0);
  await shot("6-datasets");

  // Narrow screens must not scroll sideways
  await page.getByRole("tab", { name: "两个时段" }).click();
  await waterfall.waitFor();
  await page.setViewportSize({ width: 900, height: 900 });
  await checkNoSidewaysScroll(page);
  await page.setViewportSize({ width: 1440, height: 1000 });

  // Delete with impact and a frozen report
  await goTo(page, "导入与数据集");
  const row = page.getByTestId("imports").locator("li", { hasText: "export_20251201" });
  await btn("删除", row).click();
  const del = page.getByRole("dialog", { name: "删除这份导入" });
  await del.getByText("冻结的报告").waitFor();
  check("delete impact is exact", /仅这份导入包含的\s*60\s*条/.test(await del.innerText()));
  await shot("7-delete");
  await btn("删除导入，保留冻结报告", del).click();
  await page.getByText(/已删除导入/).waitFor();
  await page.waitForFunction(() => document.querySelectorAll(".picks .el-checkbox").length === 1);
  check("import deleted and list refreshed", true);

  check(`no page errors or external requests ${traffic.problems.join("; ")}`, traffic.problems.length === 0);
  check("no remark in any API response", !traffic.leaked);

  // Pages can look fine while the server fails, so check it directly, including under load.
  const datasets = [];
  for (const g of await (await fetch(`${server.apiBase}/api/groups`)).json())
    datasets.push(...(await (await fetch(`${server.apiBase}/api/groups/${g.group_id}/datasets`)).json()));
  const ids = datasets.map((d) => d.dataset_id);
  const compare = async (i: number) => {
    const [route, body] =
      i % 2 ? ["periods", { dataset_id: ids[0] }] : ["datasets", { dataset_a: ids[0], dataset_b: ids.at(-1) }];
    const res = await fetch(`${server.apiBase}/api/compare/${route}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return `${res.status} ${await res.text()}`;
  };
  const serial = [await compare(0), await compare(1)];
  const parallel = await Promise.all(Array.from({ length: 48 }, (_, i) => compare(i)));
  check(
    "48 parallel comparisons equal the serial ones",
    serial.every((r) => r.startsWith("200 ")) && parallel.every((r, i) => r === serial[i % 2]),
  );
  check(`no unexpected HTTP failure ${traffic.badResponses.join("; ")}`, traffic.badResponses.length === 0);
  check("server is still running", server.isRunning());
  check("no exception in the server log", !/Traceback|Exception|\bERROR\b/.test(server.log()));
});

test("a dataset can cover one period only", async ({ page }) => {
  await openWorkbench(page, server, /REMARK/);
  await goTo(page, "导入与数据集");
  const datasets = page.getByTestId("datasets");
  await datasets.getByRole("button", { name: "截取一段时间" }).first().click();
  const form = page.getByTestId("merge-builder");
  const reach = await form.getByText(/这些导入的消息从/).innerText();
  const [first = "", last = ""] = reach.match(/\d{4}-\d\d-\d\d/g) ?? [];
  check("the form says how far the messages reach", first && first < last);
  const day = (iso: string, plus: number) =>
    new Date(Date.parse(`${iso}T00:00:00Z`) + plus * 86_400_000).toISOString().slice(0, 10);
  const [from, to] = [day(first, 2), day(first, 5)];
  await form.getByPlaceholder("全部时间").first().fill(from);
  await form.getByPlaceholder("全部时间").last().fill(to);
  await page.keyboard.press("Enter");
  await form.getByText(/条记录在所选时间之外/).waitFor();
  await page.screenshot({ path: test.info().outputPath("period.png"), fullPage: true });
  await form.getByRole("button", { name: "创建数据集" }).click();
  await page.getByText(`只看 ${from} 到 ${to}`).waitFor();
  await goTo(page, "概览");
  await page.getByText("这个数据集只取了一段时间").waitFor();
  const text = await page.locator("main").innerText();
  check("the statistics stay inside the period", text.includes(from) && text.includes("共 4 天"));
});
