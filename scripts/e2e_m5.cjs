// M5 browser test: production build + real API + local OpenAI stub over synthetic data, then the
// exported HTML and ZIP opened with every network request blocked (headless Edge/Chromium).
// Usage: node scripts/e2e_m5.cjs [screenshot_dir]     (needs `playwright` on NODE_PATH)
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "..");
const dist = path.join(root, "frontend/apps/workbench/dist");
const work = fs.mkdtempSync(path.join(os.tmpdir(), "qcr-m5-"));
const shots = process.argv[2] ?? work;
fs.mkdirSync(shots, { recursive: true });
const port = 20000 + (process.pid % 20000);
const llmPort = port + 1;
const apiBase = `http://127.0.0.1:${port}`;
const ORIGIN = "http://workbench.invalid";
const server = spawn(
  path.join(root, "backend/.venv/bin/python"),
  ["-W", "ignore", path.join(root, "scripts/e2e_m5_seed.py"), work, String(port), String(llmPort)],
  { stdio: ["ignore", "pipe", "pipe"] },
);
let serverLog = "";
for (const stream of [server.stdout, server.stderr]) stream.on("data", (c) => (serverLog += c));

let passed = 0;
function check(name, value) {
  assert.ok(value, name);
  passed += 1;
  console.log("PASS", name);
}
const llmCalls = () => {
  const file = path.join(work, "llm.jsonl");
  return fs.existsSync(file)
    ? fs.readFileSync(file, "utf8").trim().split("\n").map((l) => JSON.parse(l))
    : [];
};
async function waitForServer() {
  for (let i = 0; i < 300; i += 1) {
    if (server.exitCode !== null) throw new Error(`seed server exited early\n${serverLog}`);
    try {
      if ((await fetch(`${apiBase}/api/groups`)).ok) return;
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("seed server did not start");
}

async function openOffline(browser, file, name) {
  const context = await browser.newContext({ offline: true, viewport: { width: 1200, height: 900 } });
  const page = await context.newPage();
  const problems = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("request", (r) => {
    const url = r.url();
    if (!url.startsWith("file:") && !url.startsWith("data:")) problems.push(`request ${url}`);
  });
  await page.goto(pathToFileURL(file).href);
  await page.locator(".recap-scene").waitFor();
  check(`${name}: opens offline with no request and no script error ${problems.join("; ")}`, !problems.length);
  return { page, problems, close: () => context.close() };
}

async function main() {
  await waitForServer();
  const browser = await chromium.launch({ channel: process.env.E2E_CHANNEL ?? "msedge", headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const problems = [];
    const badResponses = [];
    let leaked = false;
    page.on("pageerror", (e) => problems.push(e.message));
    page.on("dialog", (d) => d.accept());
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== ORIGIN) {
        problems.push(`external request ${url.origin}`);
        return route.abort();
      }
      if (!url.pathname.startsWith("/api/")) {
        return route.fulfill({ path: path.join(dist, url.pathname === "/" ? "index.html" : url.pathname) });
      }
      const res = await route.fetch({ url: apiBase + url.pathname + url.search });
      if (!res.ok()) badResponses.push(`${res.status()} ${url.pathname}`);
      if (/CANARY_REMARK|sk-e2e-secret/.test(await res.text())) leaked = true;
      return route.fulfill({ response: res });
    });
    const btn = (name, scope = page) => scope.getByRole("button", { name, exact: true });
    const nav = (name) => page.getByRole("button", { name: new RegExp(`^${name}`) }).click();
    const tab = (name) => page.getByRole("tab", { name, exact: true }).click();
    const shot = (name) => page.screenshot({ path: path.join(shots, `${name}.png`), fullPage: true });
    const dialog = page.getByRole("dialog");
    /** Read and tick every batch in the open dialog, then send. */
    const confirmAll = async () => {
      for (const li of await dialog.locator(".batches > li").all()) {
        if (await btn("查看内容", li).count()) await btn("查看内容", li).click();
        await li.locator("pre").first().waitFor();
        for (const box of await li.locator('input[type="checkbox"]').all()) await box.check();
      }
      await dialog.getByRole("button", { name: /^发送所选/ }).click();
    };

    // 1. Off by default, and turning it on takes explicit settings.
    await page.goto(`${ORIGIN}/`);
    await nav("AI 叙事");
    await page.getByTestId("ai-off").waitFor();
    check("AI is off by default", llmCalls().length === 0);
    await btn("去设置").click();
    await page.getByTestId("ai-switch").check();
    await page.getByLabel("服务地址").fill(`http://127.0.0.1:${llmPort}/v1`);
    await page.getByLabel("模型名称").fill("stub-model");
    await page.getByLabel("密钥").fill("sk-e2e-secret-000000");
    await btn("用于全部五项").click();
    await page.getByText("已把地址、模型和刚填写的密钥用于全部五项").waitFor();
    check("stored key is masked", (await page.getByLabel("密钥").getAttribute("placeholder")).includes("••••0000"));
    check("key field is emptied", (await page.getByLabel("密钥").inputValue()) === "");
    await shot("1-settings");

    // 2. Narrative: read, confirm, then confirm the second phase.
    await tab("生成");
    await page.getByLabel("虚构小剧场").check();
    await btn("预览要发送的内容").first().click();
    await dialog.getByText("还没有发送").waitFor();
    check("nothing was sent for the preview", llmCalls().length === 0);
    await dialog.locator("pre").first().waitFor();
    const request = await dialog.locator("pre").nth(1).innerText();
    check("the preview shows pseudonyms only", /P0\d：/.test(request) && !/爱丽丝|鲍勃|3100/.test(request));
    await shot("2-preview-map");
    await confirmAll();
    await dialog.getByText("需要重新确认").waitFor({ timeout: 15000 });
    const maps = llmCalls().length;
    check("reduce waits for its own confirmation", maps > 0);
    await shot("3-preview-reduce");
    await confirmAll();
    await page.getByRole("heading", { name: "人物志" }).waitFor({ timeout: 15000 });
    check("one more request finished the narrative", llmCalls().length === maps + 1);

    // 3. Review desk: evidence, approval, a blocked edit, and a repaired edit.
    await page.locator("article .link").first().click();
    await page.locator(".drawer-panel .drawer-msg").first().waitFor();
    check("evidence opens the original context", true);
    await btn("关闭", page.locator(".drawer-panel")).click();
    const role = page.locator('article[data-kind="role"]');
    await btn("编辑", role).click();
    await role.getByLabel("正文").fill("足足说了 999 条。");
    await btn("保存并重新核验", role).click();
    await role.getByText("未通过核验").waitFor();
    check("an edit with an invented number is blocked", (await btn("批准", role).count()) === 0);
    await btn("编辑", role).click();
    await role.getByLabel("正文").fill("爱丽丝常常起头，说话很有画面。");
    await btn("保存并重新核验", role).click();
    await role.getByText("待人工复核").waitFor();
    const theatre = page.locator('article[data-kind="theatre"]');
    await btn("编辑", theatre).click();
    await btn("保存并重新核验", theatre).click();
    await theatre.locator("form").waitFor({ state: "detached" });
    check("saving an unchanged scene keeps it valid", (await theatre.getAttribute("data-status")) === "passed");
    for (;;) {
      const next = btn("批准").first();
      if (!(await next.count())) break;
      const left = await btn("批准").count();
      await next.click();
      await page.waitForFunction(
        (n) => [...document.querySelectorAll("button")].filter((b) => b.textContent.trim() === "批准").length < n,
        left,
      );
    }
    await shot("4-review");

    // 3b. One grant for two different models names both before the click.
    await fetch(`${apiBase}/api/ai/config/slots/reduce`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ model: "second-model" }),
    });
    await tab("生成");
    await page.getByLabel("确认方式").selectOption("preauthorized");
    await btn("预览要发送的内容").first().click();
    const steps = dialog.getByTestId("grant-steps").locator("li");
    await steps.nth(1).waitFor();
    check(
      "the grant names both destinations",
      (await steps.nth(0).innerText()).includes("stub-model") &&
        (await steps.nth(1).innerText()).includes("second-model"),
    );
    await dialog.locator("pre").first().waitFor();
    await shot("3b-grant");
    await btn("不发送", dialog).click();

    // 4. Card comments and a personal comment for the poster.
    await tab("生成");
    await btn("预览要发送的内容").nth(1).click();
    await dialog.locator("pre").first().waitFor();
    await confirmAll();
    await page.getByText(/一共留下 \d+ 条发言/).waitFor({ timeout: 15000 });
    check("card comment got its number from local statistics", true);

    // 5. On-demand readings next to an event and a comparison.
    await nav("事件、传播与名场面");
    await btn("用 AI 解读这个事件").first().click();
    await dialog.locator("pre").first().waitFor();
    await confirmAll();
    await page.getByLabel("AI 解读结果").first().waitFor({ timeout: 15000 });
    check("event reading appears next to the event", true);
    await shot("5-event-reading");
    await nav("对比与变化解释");
    await btn("用 AI 解读两期变化").click();
    await dialog.locator("pre").first().waitFor();
    check("comparison preview is ready", true);
    await btn("不发送", dialog).click();

    // 6. Images: two separate ticks, captions, and clearing.
    await nav("AI 叙事");
    await tab("图片说明");
    await btn("选中可识别的图片").click();
    const before = llmCalls().length;
    await btn("预览选中的 2 张").click();
    await dialog.locator(".thumbs img").first().waitFor();
    await dialog.getByLabel("确认发送这段文字").check();
    check("text alone cannot be sent", await dialog.getByRole("button", { name: /^发送所选/ }).isDisabled());
    await dialog.getByLabel("确认发送这些图片").check();
    await shot("6-images-preview");
    await dialog.getByRole("button", { name: /^发送所选/ }).click();
    await page.getByText("纯色方块图样0").waitFor({ timeout: 15000 });
    check("two unique images needed one request", llmCalls().length === before + 1);
    await btn("清空图片说明（2）").click();
    await page.getByText("已清空 2 条图片说明").waitFor();
    check("captions can be cleared", (await page.getByText("纯色方块图样0").count()) === 0);

    // 7. Studio: attach, switch the scene off, freeze, export.
    await nav("回顾工坊");
    await page.getByRole("button", { name: /新建回顾计划/ }).click();
    const panel = page.getByTestId("studio-ai");
    for (const kind of ["深度叙事", "卡片短评"]) {
      const option = panel.locator("option", { hasText: `${kind} ·` }).first();
      await panel.getByLabel("选择文案").selectOption(await option.getAttribute("value"));
      await btn("放入报告", panel).click();
      await panel.getByText(/^已放入 \d+ 段/).waitFor();
      await page.waitForTimeout(300);
    }
    const canvas = page.locator(".preview-canvas");
    await canvas.locator("#zone-creative").waitFor();
    check("three zones are visible", (await canvas.locator("#zone-facts, #zone-interpretation, #zone-creative").count()) === 3);
    check("scene lines are marked as invented", (await canvas.innerText()).includes("以下台词全部虚构"));
    await shot("7-studio");
    await panel.getByLabel("小剧场").uncheck();
    await canvas.getByText("以下台词全部虚构").waitFor({ state: "detached" });
    check("the theatre can be switched off", (await canvas.locator('[data-kind="award"]').count()) > 0);
    await panel.getByLabel("小剧场").check();
    await canvas.getByText("以下台词全部虚构").waitFor();
    await btn("一键冻结报告").click();
    await page.getByText("报告已成功冻结").waitFor();

    const group = (await (await fetch(`${apiBase}/api/groups`)).json())[0].group_id;
    const plans = await (await fetch(`${apiBase}/api/groups/${group}/plans`)).json();
    const planId = plans[0].plan_id;
    const save = async (kind, file, body = {}) => {
      const res = await fetch(`${apiBase}/api/plans/${planId}/export/${kind}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      assert.ok(res.ok, `${kind} export`);
      fs.writeFileSync(path.join(work, file), Buffer.from(await res.arrayBuffer()));
      return path.join(work, file);
    };
    const html = await openOffline(browser, await save("html", "report.html"), "single HTML");
    const text = await html.page.locator("body").innerText();
    check("offline HTML has all three zones", ["记录事实", "AI 解读", "AI 创作"].every((t) => text.includes(t)));
    check("offline HTML shows coverage and evidence", /AI 阅读了 [\d,]+ \/ [\d,]+ 条/.test(text) && text.includes("依据"));
    check("the approved edit is in the report", text.includes("爱丽丝常常起头"));
    await html.page.screenshot({ path: path.join(shots, "8-offline-html.png"), fullPage: true });
    for (const theme of ["现代纪实", "暗黑霓虹"]) {
      const pill = html.page.getByRole("button", { name: theme });
      if (await pill.count()) await pill.first().click();
    }
    check("themes switch offline", !html.problems.length);
    await html.close();

    const site = path.join(work, "site");
    execFileSync("unzip", ["-q", await save("zip", "site.zip"), "-d", site]);
    const index = await openOffline(browser, path.join(site, "index.html"), "static site");
    check("static site has the AI zones", (await index.page.locator("#zone-creative").count()) === 1);
    await index.close();
    const member = fs.readdirSync(path.join(site, "members")).find((f) => /^p\d+\.html$/.test(f));
    await (await openOffline(browser, path.join(site, "members", member), "member page")).close();
    for (const [name, body] of [
      ["9-poster-group", { scope: "group" }],
      ["9-poster-long", { scope: "group", preset_id: "group-long" }],
    ])
      fs.copyFileSync(await save("poster", `${name}.png`, body), path.join(shots, `${name}.png`));

    // 8. Hiding a member reaches the frozen AI copy.
    await fetch(`${apiBase}/api/groups/${group}/members/${encodeURIComponent("uid:u_alice_ai")}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ hide_in_share: true }),
    });
    const hidden = await openOffline(browser, await save("html", "hidden.html"), "re-export after hiding");
    check("hidden member left the frozen AI copy", !(await hidden.page.content()).includes("爱丽丝"));
    await hidden.close();

    // 9. Narrow screens, then delete the group.
    await nav("AI 叙事");
    await tab("文案复核");
    await page.setViewportSize({ width: 900, height: 900 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    check(`no horizontal overflow at 900px (${overflow})`, overflow <= 0);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await nav("导入与数据集");
    await btn("删除整个群").click();
    await dialog.getByLabel("输入群名以确认").fill("合成叙事群");
    await dialog.locator('input[type="checkbox"]').check();
    await btn("删除全部数据", dialog).click();
    await page.getByText("已删除“合成叙事群”的全部数据").waitFor();
    check("group is gone", (await (await fetch(`${apiBase}/api/groups`)).json()).length === 0);

    const calls = llmCalls();
    check(`the model never received an identity (${calls.length} requests)`, calls.every((c) => !c.leaked.length));
    check("every request carried the key", calls.every((c) => c.auth));
    check(`no page error or external request ${problems.join("; ")}`, !problems.length);
    check("no remark or key in any API response", !leaked);
    check(`no unexpected HTTP failure ${badResponses.join("; ")}`, !badResponses.length);
    check(`no exception in the server log ${serverLog.slice(0, 300)}`, !/Traceback|\bERROR\b/.test(serverLog));
    console.log(`\n${passed} checks passed; screenshots in ${shots}`);
  } finally {
    await browser.close();
  }
}

main()
  .catch((err) => {
    console.error(err);
    if (serverLog) console.error(serverLog.slice(-2000));
    process.exitCode = 1;
  })
  .finally(() => {
    server.kill();
    if (shots !== work) fs.rmSync(work, { recursive: true, force: true });
  });
