// The optional AI layer against a local stub, then the exported HTML and ZIP opened offline.
import { test, type Browser, type Locator, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import {
  check,
  checkNoSidewaysScroll,
  confirmBox,
  goTo,
  openWorkbench,
  startSeedServer,
  type SeedServer,
} from "./support/workbench";

let server: SeedServer;
test.beforeAll(async () => {
  server = await startSeedServer("ai_seed");
});
test.afterAll(() => server?.stop());

function llmCalls(): { leaked: string[]; auth: boolean }[] {
  const file = path.join(server.workDir, "llm.jsonl");
  if (!fs.existsSync(file)) return [];
  return fs
    .readFileSync(file, "utf8")
    .trim()
    .split("\n")
    .map((l) => JSON.parse(l));
}

async function openOffline(browser: Browser, file: string, name: string) {
  const context = await browser.newContext({ offline: true, viewport: { width: 1200, height: 900 } });
  const page = await context.newPage();
  const problems: string[] = [];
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

/** The exported page as a browser shows it, without the buttons on top. */
async function photograph(browser: Browser, file: string, width: number): Promise<Buffer> {
  const context = await browser.newContext({ viewport: { width, height: 600 }, deviceScaleFactor: 2 });
  const page = await context.newPage();
  await page.goto(pathToFileURL(file).href);
  await page.locator(".recap-toolbar").evaluate((e) => e.remove());
  const picture = await page.locator(".recap-scene").screenshot();
  await context.close();
  return picture;
}

/**
 * Share of the picture that clearly differs, or 1 when the sizes do. Compared in blocks
 * of 16 pixels: systems smooth the edges of letters differently on a page and on a canvas, which
 * says nothing about the report, while a line that moved or is missing still shows.
 */
async function differentPixels(page: Page, a: Buffer, b: Buffer): Promise<number> {
  return page.evaluate(
    async (sources) => {
      const [x, y] = await Promise.all(
        sources.map(async (src) => {
          const image = new Image();
          image.src = src;
          await image.decode();
          const [width, height] = [Math.floor(image.width / 16), Math.floor(image.height / 16)];
          const pen = Object.assign(document.createElement("canvas"), { width, height }).getContext("2d")!;
          // Halving four times averages every pixel; one big step would skip most of them.
          pen.canvas.width = width * 16;
          pen.canvas.height = height * 16;
          pen.drawImage(image, 0, 0);
          for (let k = 16; k > 1; k /= 2) {
            pen.globalCompositeOperation = "copy";
            pen.drawImage(pen.canvas, 0, 0, width * k, height * k, 0, 0, (width * k) / 2, (height * k) / 2);
          }
          return pen.getImageData(0, 0, width, height);
        }),
      );
      if (x.width !== y.width || Math.abs(x.height - y.height) > 1) return 1;
      const size = Math.min(x.data.length, y.data.length);
      let differ = 0;
      for (let i = 0; i < size; i += 4)
        if ([0, 1, 2].some((k) => Math.abs(x.data[i + k] - y.data[i + k]) > 40)) differ += 1;
      return differ / (size / 4);
    },
    [a, b].map((png) => `data:image/png;base64,${png.toString("base64")}`),
  );
}

test("AI words on the pages, in the report, and in offline exports", async ({ page, browser }) => {
  const btn = (name: string | RegExp, scope: Page | Locator = page) =>
    scope.getByRole("button", { name, exact: typeof name === "string" });
  const nav = (name: string) => goTo(page, name);
  const tab = (name: string) => page.getByRole("tab", { name, exact: true }).click();
  const shot = (name: string) =>
    page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
  const dialog = page.getByRole("dialog");
  const dock = page.getByLabel("AI 正在做的事");
  const main = page.locator("main");

  // 1. Off by default. A click on a page leads to the settings instead of sending anything.
  const traffic = await openWorkbench(page, server, /CANARY_REMARK|sk-e2e-secret/);
  await nav("事件与名场面");
  await btn(/^让 AI 整理这/).first().click();
  await dialog.getByText("AI 功能还没有开启").waitFor();
  check("AI is off by default", llmCalls().length === 0);
  await btn("去设置", dialog).click();
  await page.getByTestId("ai-switch").locator(".el-switch__core").click();
  await page.getByLabel("服务地址").fill(`http://127.0.0.1:${server.llmPort}/v1`);
  await page.getByLabel("模型名称").fill("stub-model");
  await page.getByLabel("密钥").fill("sk-e2e-secret-000000");
  await btn("保存").click();
  await page.getByText("已保存").first().waitFor();
  check("stored key is masked", (await page.getByLabel("密钥").getAttribute("placeholder"))?.includes("••••0000"));
  check("key field is emptied", (await page.getByLabel("密钥").inputValue()) === "");
  await page.locator(".el-radio-button", { hasText: "识图模型" }).click();
  await page.getByLabel("服务地址").fill(`http://127.0.0.1:${server.llmPort}/v1`);
  await page.getByLabel("模型名称").fill("stub-eyes");
  await btn("保存").click();
  await shot("1-settings");

  // 2. One permission for the group, then everything goes straight through.
  await nav("事件与名场面");
  await main.getByText("热议事件").first().waitFor();
  await shot("2a-events-before");
  await btn(/^让 AI 整理这 \d+ 个/).click();
  await dialog.getByText("同意一次就够了").waitFor();
  await page.waitForTimeout(400);
  check("the permission names the destination", (await dialog.innerText()).includes(`127.0.0.1:${server.llmPort}`));
  check("nothing was sent before the answer", llmCalls().length === 0);
  await shot("2b-permission");
  await btn("同意并开始", dialog).click();
  await page.getByTestId("event").getByText("剧本杀开场记").waitFor({ timeout: 15000 });
  await btn(/^让 AI 整理/).waitFor({ state: "detached", timeout: 15000 });
  const moments = llmCalls().length;
  check("every moment was read once", moments > 0 && (await main.locator(".picks li").count()) === moments);
  await shot("2c-events-after");

  // 3. Changing the words, going back to the original, and coming back later.
  const event = page.getByTestId("event");
  await btn("改一改", event).click();
  await dialog.getByLabel("标题").fill("爱丽丝开场夜");
  await btn("保存", dialog).click();
  await event.getByRole("heading", { name: "爱丽丝开场夜" }).waitFor();
  await btn("恢复原样", event).click();
  await event.getByRole("heading", { name: /热议事件/ }).waitFor();
  await btn("显示 AI 写的版本", event).click();
  await event.locator(".quotes button").first().click();
  await page.locator(".message-drawer .message").first().waitFor();
  await page.keyboard.press("Escape");
  await page.locator(".message-drawer").waitFor({ state: "hidden" });
  await page.reload();
  await page.getByTestId("event").getByText("先起了头").waitFor();
  check("the words are still there after a reload", (await main.innerText()).includes("爱丽丝开场夜"));
  await tab("名场面候选");
  await main.getByText("爱丽丝开场夜").waitFor();
  check("the same conversation is not read twice", (await btn(/^让 AI 整理/).count()) === 0);
  await shot("3-highlights");

  // 4. The other pages.
  await nav("互动网络");
  await tab("两个人之间").catch(() => undefined);
  await btn("让 AI 说说这两个人").click();
  await main.getByText("剧本杀开场记").waitFor({ timeout: 15000 });
  await shot("4a-pair");
  await nav("成员");
  await btn(/^让 AI 给 \d+ 个人写小传/).click();
  await main.locator(".epithet").first().waitFor({ timeout: 15000 });
  await shot("4b-members");
  await nav("话题与词库");
  await btn(/^让 AI 挑词/).click();
  await main.getByText(/AI 去掉了 \d+ 个太普通的词/).waitFor({ timeout: 15000 });
  await shot("4c-topics");
  await nav("对比");
  await btn("让 AI 说说有什么变化").click();
  await main.getByText("剧本杀开场记").waitFor({ timeout: 15000 });
  await nav("概览");
  await btn("让 AI 写一篇群史").click();
  await main.getByText("先是写剧本，后来全在接龙。").waitFor({ timeout: 15000 });
  await shot("4d-overview");

  // 5. Pictures are not part of the permission until the user says so.
  await nav("图片与表情");
  const before = llmCalls().length;
  await btn(/^让 AI 看图写说明/).click();
  await dialog.getByText("授权里不包括发送图片").waitFor();
  check("no picture went out before", llmCalls().length === before);
  await btn("同意并开始", dialog).click();
  await main.getByText("纯色方块图样0").waitFor({ timeout: 15000 });
  check("two unique images needed one request", llmCalls().length === before + 1);
  await shot("5-pictures");

  // 6. Studio: help with the draft, undo, and again.
  await nav("回顾工坊");
  await btn("新建报告").click();
  await btn("生成", dialog).click();
  const canvas = page.locator(".preview-canvas");
  await canvas.locator(".moments").locator(".ai-mark").first().waitFor();
  check("the report took the edited title over", (await canvas.innerText()).includes("爱丽丝开场夜"));
  await page.getByRole("button", { name: /^名场面/ }).first().click();
  await page.getByRole("button", { name: /^热闹时刻/ }).click();
  await page.getByTestId("candidates").getByText("爱丽丝开场夜").waitFor();
  check("the picker shows the AI story", (await page.getByTestId("candidates").innerText()).includes("先起了头"));
  await shot("6a-picker");
  await btn("返回").click();
  await tab("AI");
  const panel = page.getByTestId("studio-ai");
  await panel.locator(".el-checkbox", { hasText: "小剧场" }).first().click();
  await btn("开始", panel).click();
  await panel.getByText("都已放进草稿").waitFor({ timeout: 15000 });
  await canvas.getByText("以下台词全部虚构").waitFor();
  check("chapter comments are in the preview", (await canvas.innerText()).includes("这一章全靠大家嘴硬"));
  await btn("撤销这次改动", panel).click();
  await canvas.getByText("以下台词全部虚构").waitFor({ state: "detached" });
  await btn("开始", panel).click();
  await canvas.getByText("以下台词全部虚构").waitFor({ timeout: 15000 });
  await shot("6-studio");

  // The same help for one person's page, and nothing is lost by looking at another tab meanwhile.
  const bar = page.locator(".preview-bar");
  await bar.locator(".el-segmented__item", { hasText: "个人" }).click();
  await tab("AI");
  const own = page.getByTestId("personal-ai");
  check("the group panel makes room for the personal one", !(await panel.isVisible()));
  const owner = (await canvas.locator("h1").innerText()).trim();
  await btn(`编${owner}的`, own).click();
  await tab("章节");
  await canvas.getByText("剧本先欠着，人别走。").waitFor({ timeout: 15000 });
  check("a word has its comment", (await canvas.locator("#chapter-personal-vocab").innerText()).includes("说了就当做了"));
  check("chapters have their opening line", (await canvas.innerText()).includes("你又来了。"));
  await tab("AI");
  await own.getByText("编好了 1 个人的个人页").waitFor();
  await shot("6b-personal");
  await btn(/^还没编的 \d+ 个人都编/, own).click();
  await own.getByText(/编好了 [2-9] 个人的个人页/).waitFor({ timeout: 20000 });
  await btn("撤销这次改动", own).click();
  check("undo leaves the page written before", (await canvas.innerText()).includes("剧本先欠着"));
  await bar.locator(".el-segmented__item", { hasText: "整个群" }).click();
  await btn("冻结").click();
  await confirmBox(page, "冻结");
  await page.getByText("报告已冻结，统计不会再变").waitFor();
  check("no panel is left open", (await dock.count()) === 0);

  const group = (await (await fetch(`${server.apiBase}/api/groups`)).json())[0].group_id;
  const plans = await (await fetch(`${server.apiBase}/api/groups/${group}/plans`)).json();
  const planId = plans[0].plan_id;
  const preview: { personalBundles: { personId: string; displayName: string }[] } = (
    await (await fetch(`${server.apiBase}/api/plans/${planId}/preview`)).json()
  ).bundle;
  const save = async (kind: string, file: string, body: object = {}) => {
    const res = await fetch(`${server.apiBase}/api/plans/${planId}/export/${kind}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    check(`${kind} export`, res.ok);
    fs.writeFileSync(path.join(server.workDir, file), Buffer.from(await res.arrayBuffer()));
    return path.join(server.workDir, file);
  };
  const html = await openOffline(browser, await save("html", "report.html"), "single HTML");
  const text = await html.page.locator("body").innerText();
  check(
    "offline HTML has the story, the comments, and the awards",
    ["剧本未完", "这一章全靠大家嘴硬", "接棒奖", "由人工智能依据聊天记录生成"].every((t) => text.includes(t)),
  );
  await html.page.screenshot({ path: test.info().outputPath("7-offline-html.png"), fullPage: true });
  check("the closing strip is on the page", await html.page.getByText("生成同款报告").isVisible());
  for (const theme of ["现代纪实", "暗黑霓虹"]) {
    const pill = html.page.getByRole("button", { name: theme });
    if (await pill.count()) await pill.first().click();
    await html.page.screenshot({ path: test.info().outputPath(`7-${theme}.png`), fullPage: true });
  }
  await html.page.getByRole("button", { name: "个人回顾" }).click();
  await html.page.locator(".story").first().waitFor();
  await html.page.screenshot({ path: test.info().outputPath("8-offline-personal.png"), fullPage: true });
  check("themes and views switch offline", !html.problems.length);
  await html.close();

  const site = path.join(server.workDir, "site");
  execFileSync("unzip", ["-q", await save("zip", "site.zip"), "-d", site]);
  const index = await openOffline(browser, path.join(site, "index.html"), "static site");
  check("static site has the awards", (await index.page.locator("#zone-creative").count()) === 1);
  await index.close();
  const member = fs.readdirSync(path.join(site, "members")).find((f) => /^p\d+\.html$/.test(f)) ?? "";
  await (await openOffline(browser, path.join(site, "members", member), "member page")).close();

  // The picture is the report itself, compared pixel by pixel with the exported page.
  await page.getByRole("button", { name: "导出", exact: true }).click();
  const drawer = page.getByRole("dialog", { name: "导出" });
  for (const [name, who, layout, width] of [
    ["9-picture-group", "整个群", "电脑版式", 800],
    ["9-picture-personal", "爱丽丝的个人回顾", "手机版式", 430],
  ] as const) {
    await drawer.getByLabel("图片里是谁的回顾").click();
    await page.getByRole("option", { name: who }).click();
    await drawer.locator(".el-segmented__item", { hasText: layout }).click();
    const [file] = await Promise.all([page.waitForEvent("download"), btn("导出图片", drawer).click()]);
    check(`${name} is named after the report`, file.suggestedFilename().startsWith("合成叙事群"));
    const made = test.info().outputPath(`${name}.png`);
    await file.saveAs(made);
    const person = who === "整个群" ? {} : { person_id: preview.personalBundles.find((p) => who.startsWith(p.displayName))?.personId };
    const want = await photograph(browser, await save("html", `${name}.html`, person), width);
    fs.writeFileSync(test.info().outputPath(`${name}-page.png`), want);
    const share = await differentPixels(page, fs.readFileSync(made), want);
    check(`${name} looks like the page (${(share * 100).toFixed(3)} % of it differs)`, share < 0.0001);
  }
  await shot("9-export");
  await page.keyboard.press("Escape");

  // 7. Hiding a member reaches the frozen AI copy.
  await fetch(`${server.apiBase}/api/groups/${group}/members/${encodeURIComponent("uid:u_alice_ai")}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ hide_in_share: true }),
  });
  const hidden = await openOffline(browser, await save("html", "hidden.html"), "re-export after hiding");
  check("hidden member left the frozen AI copy", !(await hidden.page.content()).includes("爱丽丝"));
  await hidden.close();

  // 8. What was sent can be read again, and the permission taken back.
  await nav("AI 设置");
  await tab("授权与用量");
  await page.locator(".el-table__expand-icon").first().click();
  await page.locator(".inner .el-button").first().click();
  await dialog.locator("pre").first().waitFor();
  check("the request shows no name", !/爱丽丝|鲍勃|3100/.test(await dialog.innerText()));
  await page.keyboard.press("Escape");
  await shot("10-usage");
  await btn("收回授权").click();
  await page.getByText("还没有授权").waitFor();
  await page.setViewportSize({ width: 900, height: 900 });
  await checkNoSidewaysScroll(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await nav("导入与数据集");
  await btn("删除整个群").click();
  await dialog.getByLabel("输入群名以确认").fill("合成叙事群");
  await dialog.locator(".el-checkbox").click();
  await btn("删除全部数据", dialog).click();
  await page.getByText("已删除“合成叙事群”的全部数据").waitFor();
  check("group is gone", (await (await fetch(`${server.apiBase}/api/groups`)).json()).length === 0);

  const calls = llmCalls();
  check(`the model never received an identity (${calls.length} requests)`, calls.every((c) => !c.leaked.length));
  check("text requests carried the key", calls.filter((c) => c.auth).length >= calls.length - 1);
  check(`no page error or external request ${traffic.problems.join("; ")}`, !traffic.problems.length);
  check("no remark or key in any API response", !traffic.leaked);
  check(`no unexpected HTTP failure ${traffic.badResponses.join("; ")}`, !traffic.badResponses.length);
  check(`no exception in the server log ${server.log().slice(0, 300)}`, !/Traceback|\bERROR\b/.test(server.log()));
});
