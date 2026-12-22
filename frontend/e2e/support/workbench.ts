/** Runs the production build against a real API process that holds synthetic data only. */
import { expect, type Locator, type Page } from "@playwright/test";
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "../../..");
const DIST = path.join(ROOT, "frontend/apps/workbench/dist");
const VENV_PYTHON = path.join(ROOT, "backend/.venv/bin/python");
/** Never resolves, so a request that escapes the route handler cannot reach anything. */
export const ORIGIN = "http://workbench.invalid";

export interface SeedServer {
  apiBase: string;
  llmPort: number;
  workDir: string;
  log: () => string;
  isRunning: () => boolean;
  stop: () => void;
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address() as net.AddressInfo;
      probe.close(() => resolve(port));
    });
  });
}

/** Start `seeds/<name>.py` and wait until its API answers. */
export async function startSeedServer(name: string): Promise<SeedServer> {
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), "qgy-e2e-"));
  const [port, llmPort] = [await freePort(), await freePort()];
  const python = fs.existsSync(VENV_PYTHON) ? VENV_PYTHON : "python3";
  const script = path.join(import.meta.dirname, "../seeds", `${name}.py`);
  const child = spawn(python, [script, workDir, String(port), String(llmPort)], {
    stdio: ["ignore", "pipe", "pipe"],
  });
  let log = "";
  for (const stream of [child.stdout, child.stderr]) stream.on("data", (c) => (log += String(c)));
  const isRunning = () => child.exitCode === null && child.signalCode === null;
  const stop = () => {
    child.kill();
    fs.rmSync(workDir, { recursive: true, force: true });
  };
  const apiBase = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 300 && isRunning(); i += 1) {
    try {
      if ((await fetch(`${apiBase}/api/groups`)).ok) {
        return { apiBase, llmPort, workDir, log: () => log, isRunning, stop };
      }
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  stop();
  throw new Error(`seed server "${name}" did not start\n${log}`);
}

export interface Traffic {
  problems: string[];
  badResponses: string[];
  leaked: boolean;
  /** Path of one API request to answer with a synthetic failure. */
  failNext: string | null;
}

/** Serve the build and proxy the API; everything else is blocked and recorded as a problem. */
export async function openWorkbench(
  page: Page,
  server: SeedServer,
  secrets: RegExp,
): Promise<Traffic> {
  const traffic: Traffic = { problems: [], badResponses: [], leaked: false, failNext: null };
  page.on("pageerror", (e) => traffic.problems.push(e.message));
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== ORIGIN) {
      traffic.problems.push(`external request ${url.origin}`);
      return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) {
      const file = url.pathname === "/" ? "index.html" : url.pathname;
      return route.fulfill({ path: path.join(DIST, file) });
    }
    if (traffic.failNext === url.pathname) {
      traffic.failNext = null;
      return route.fulfill({ status: 500, json: { error: { code: "X", message: "合成故障" } } });
    }
    const res = await route.fetch({ url: server.apiBase + url.pathname + url.search });
    if (!res.ok()) traffic.badResponses.push(`${res.status()} ${url.pathname}`);
    if (secrets.test(await res.text())) traffic.leaked = true;
    return route.fulfill({ response: res });
  });
  await page.goto(`${ORIGIN}/`);
  return traffic;
}

export function check(name: string, value: unknown): void {
  expect(value, name).toBeTruthy();
}

/** Open a page from the side menu. */
export async function goTo(page: Page, name: string): Promise<void> {
  await page.getByRole("navigation", { name: "主导航" }).getByRole("link", { name, exact: true }).click();
}

/** Choose an option of a drop-down list by part of its text. */
export async function pick(page: Page, scope: Page | Locator, label: string, option: string): Promise<void> {
  // The chosen text lies over the input, so the click goes to the box around both.
  await scope.locator(".el-select", { has: page.getByRole("combobox", { name: label, exact: true }) }).click();
  await page.locator(".el-select-dropdown__item:visible", { hasText: option }).first().click();
}

/** Tick or untick a checkbox through its visible label. */
export async function toggle(scope: Page | Locator, label: string | RegExp): Promise<void> {
  await scope.locator(".el-checkbox", { hasText: label }).first().click();
}

/** Answer the confirmation box that guards an action which cannot be undone. */
export async function confirmBox(page: Page, answer: string): Promise<void> {
  await page.locator(".el-message-box").getByRole("button", { name: answer, exact: true }).click();
}

/** Tables measure themselves again after a resize, so wait for the layout to settle. */
export async function checkNoSidewaysScroll(page: Page): Promise<void> {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), {
      message: "the page does not scroll sideways",
      timeout: 4_000,
    })
    .toBeLessThanOrEqual(0);
}
