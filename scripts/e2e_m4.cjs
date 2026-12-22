// M4 browser test: production build + real API over synthetic data (headless Edge/Chromium).
// Usage: node scripts/e2e_m4.cjs [screenshot_dir]     (needs `playwright` on NODE_PATH)
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const dist = path.join(root, "frontend/apps/workbench/dist");
const work = fs.mkdtempSync(path.join(os.tmpdir(), "qcr-m4-"));
const shots = process.argv[2] ?? work;
const port = 20000 + (process.pid % 20000);
const apiBase = `http://127.0.0.1:${port}`;
const ORIGIN = "http://workbench.invalid";
const server = spawn(
  path.join(root, "backend/.venv/bin/python"),
  [path.join(root, "scripts/e2e_m4_seed.py"), work, String(port)],
  { stdio: ["ignore", "pipe", "pipe"] },
);
let serverLog = "";
for (const stream of [server.stdout, server.stderr]) {
  stream.on("data", (chunk) => {
    serverLog += chunk;
    process.stderr.write(chunk);
  });
}

let passed = 0;
function check(name, value) {
  assert.ok(value, name);
  passed += 1;
  console.log("PASS", name);
}
async function waitForServer() {
  for (let i = 0; i < 150; i += 1) {
    if (server.exitCode !== null) throw new Error("seed server exited early");
    try {
      if ((await fetch(`${apiBase}/api/groups`)).ok) return;
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("seed server did not start");
}

async function main() {
  await waitForServer();
  const browser = await chromium.launch({ channel: process.env.E2E_CHANNEL ?? "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    page.setDefaultTimeout(8000);
    const problems = [];
    const badResponses = [];
    let leaked = false;
    let failNext = null;
    page.on("pageerror", (e) => problems.push(e.message));
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== ORIGIN) {
        problems.push(`external request ${url.origin}`);
        return route.abort();
      }
      if (!url.pathname.startsWith("/api/")) {
        return route.fulfill({ path: path.join(dist, url.pathname === "/" ? "index.html" : url.pathname) });
      }
      if (failNext && url.pathname === failNext) {
        failNext = null;
        return route.fulfill({ status: 500, json: { error: { code: "X", message: "合成故障" } } });
      }
      const res = await route.fetch({ url: apiBase + url.pathname + url.search });
      if (!res.ok()) badResponses.push(`${res.status()} ${url.pathname}`);
      if ((await res.text()).includes("REMARK_CANARY")) leaked = true;
      return route.fulfill({ response: res });
    });
    const btn = (name, scope = page) => scope.getByRole("button", { name, exact: true });
    const shot = (name) => page.screenshot({ path: path.join(shots, `${name}.png`), fullPage: true });
    const num = async (locator) => Number((await locator.innerText()).replace(/[^\d]/g, ""));

    await page.goto(`${ORIGIN}/`);
    await page.getByRole("button", { name: /导入与数据集/ }).click();
    await page.getByRole("button", { name: "合成测试群", exact: true }).click();
    const builder = page.getByTestId("merge-builder");
    await builder.locator(".picks li").nth(1).waitFor();
    check("only same-group imports are offered", (await builder.locator(".picks li").count()) === 2);

    // Merged dataset
    for (const box of await builder.locator('.picks input[type="checkbox"]').all()) await box.check();
    const funnel = builder.locator(".funnel dd");
    await funnel.first().waitFor();
    await page.waitForFunction(
      () => document.querySelector(".funnel dd")?.textContent?.trim() === "360",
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
    await btn("差异审计").click();
    const audit = page.getByRole("dialog", { name: "导入差异审计" });
    await audit.getByText("[已撤回]").waitFor();
    check("audit shows the effective version", (await audit.locator(".variant--active").count()) === 1);
    await audit.getByRole("tab", { name: /身份观测/ }).click();
    await audit.getByText("旧名片头衔").waitFor();
    await shot("2-conflict-audit");
    await btn("关闭", audit).click();

    // Observations degrade until both export times are confirmed
    await page.getByRole("button", { name: /对比与变化解释/ }).click();
    await page.getByRole("tab", { name: "名片与头衔观测" }).click();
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
        (n) => document.querySelectorAll('.simple-list [data-confidence="high"]').length === n,
        i + 1,
      );
    }
    await page.getByRole("button", { name: /对比与变化解释/ }).click();
    await page.getByRole("tab", { name: "名片与头衔观测" }).click();
    await obs.getByText("旧名片 → 新名片").first().waitFor();
    check("confirmed times give an ordered trail", true);
    await shot("4-observations");

    // Two-period comparison with error recovery and exact drilldown
    failNext = "/api/compare/periods";
    await page.getByRole("tab", { name: "两时段对比" }).click();
    await page.getByRole("alert").getByText("合成故障").waitFor();
    await btn("重试", page.getByRole("alert")).click();
    const waterfall = page.getByTestId("waterfall");
    await waterfall.waitFor();
    check("comparison recovers after a failed request", true);
    const labels = await waterfall
      .locator("[data-bar]")
      .evaluateAll((els) => els.map((e) => e.getAttribute("aria-label").split("：")[1].replace("\u2212", "-").replace(/[+,]/g, "")));
    const [a, c, l, n, b] = labels.map(Number);
    check(`waterfall closes exactly (${labels.join(" ")})`, a + c + l + n === b && l < 0 && n > 0);
    await waterfall.locator('[data-bar="new"]').click();
    const contributors = page.getByTestId("contributors");
    await contributors.getByText("测试丁").waitFor();
    check("canvas charts are drawn", (await page.locator(".echart-box canvas").count()) >= 2);
    await shot("5-periods");
    const drawer = page.locator(".drawer-panel");
    const cells = [
      contributors.locator(".evidence").first(),
      page.getByTestId("topics").locator(".evidence").first(),
      page.getByTestId("network").locator(".evidence").first(),
    ];
    for (const cell of cells) {
      const expected = await num(cell);
      await cell.click();
      await drawer.locator(".drawer-msg").first().waitFor();
      const sub = await drawer.locator(".drawer-sub").innerText();
      check(`drilldown total equals ${expected}`, sub.startsWith(`共 ${expected} 条`));
      await btn("关闭", drawer).click();
    }
    await btn("人均发言").click();
    check("per-capita decomposition renders", (await waterfall.locator("[data-bar]").count()) === 5);
    await btn("相邻自然月").isDisabled();
    await btn("自定义").click();
    const dates = page.locator('.custom input[type="date"]');
    for (const [i, v] of ["2025-01-01", "2025-01-05", "2025-10-10", "2025-10-20"].entries())
      await dates.nth(i).fill(v);
    await btn("开始对比").click();
    await page.getByTestId("explanation").getByText("当前范围不适用").waitFor();
    check("empty baseline shows no percentage", (await page.getByText("基期为 0，不计算").count()) > 0);
    check("empty baseline draws no waterfall", (await waterfall.count()) === 0);

    // Cross-group comparison
    await page.getByRole("tab", { name: "跨群汇总对比" }).click();
    await page.getByTestId("sides").getByText("两个不同的群").waitFor();
    const text = await page.locator(".content-area").innerText();
    check("isolation notice is visible", text.includes("成员身份严格隔离"));
    check("no member name reaches the cross-group page", !/测试[乙丙丁]|[新旧]名片/.test(text));
    check("no drilldown on the cross-group page", (await page.locator(".evidence").count()) === 0);
    await shot("6-datasets");

    // Narrow screens must not scroll sideways
    await page.getByRole("tab", { name: "两时段对比" }).click();
    await waterfall.waitFor();
    await page.setViewportSize({ width: 900, height: 900 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    check(`no horizontal page overflow at 900px (${overflow})`, overflow <= 0);
    await page.setViewportSize({ width: 1440, height: 1000 });

    // Delete with impact and a frozen report
    await page.getByRole("button", { name: /导入与数据集/ }).click();
    const row = page.locator(".simple-list li", { hasText: "export_20251201" }).filter({ has: btn("删除") });
    await btn("删除", row).click();
    const del = page.getByRole("dialog", { name: "删除这份导入" });
    await del.getByText("冻结的报告").waitFor();
    check("delete impact is exact", /仅这份导入包含的\s*60\s*条/.test(await del.innerText()));
    await shot("7-delete");
    await btn("删除导入，保留冻结报告", del).click();
    await page.getByText(/已删除导入/).waitFor();
    await page.waitForFunction(() => document.querySelectorAll(".picks li").length === 1);
    check("import deleted and list refreshed", true);

    check(`no page errors or external requests ${problems.join("; ")}`, problems.length === 0);
    check("no remark in any API response", !leaked);

    // Pages can look fine while the server fails, so check it directly, including under load.
    const datasets = [];
    for (const g of await (await fetch(`${apiBase}/api/groups`)).json())
      datasets.push(...(await (await fetch(`${apiBase}/api/groups/${g.group_id}/datasets`)).json()));
    const ids = datasets.map((d) => d.dataset_id);
    const compare = async (i) => {
      const [route, body] =
        i % 2 ? ["periods", { dataset_id: ids[0] }] : ["datasets", { dataset_a: ids[0], dataset_b: ids.at(-1) }];
      const res = await fetch(`${apiBase}/api/compare/${route}`, {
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
    check(`no unexpected HTTP failure ${badResponses.join("; ")}`, badResponses.length === 0);
    check("server is still running", server.exitCode === null && server.signalCode === null);
    check("no exception in the server log", !/Traceback|Exception|\bERROR\b/.test(serverLog));
    console.log(`\n${passed} checks passed; screenshots in ${shots}`);
  } finally {
    await browser.close();
  }
}

main()
  .catch((err) => {
    console.error(err);
    process.exitCode = 1;
  })
  .finally(() => {
    server.kill();
    if (shots !== work) fs.rmSync(work, { recursive: true, force: true });
  });
