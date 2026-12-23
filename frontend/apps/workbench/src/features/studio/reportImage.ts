/**
 * Draws an exported report into one long picture. The source is the very file "export web page"
 * gives out, laid out by this browser, so the picture cannot differ from the report.
 */

/** Sharp on phones and high-density screens. Very long reports step down until the canvas fits. */
const SCALES = [2, 1.5, 1];
/** Control characters and halves of emoji cannot be written in XML; chat messages sometimes have them. */
const NOT_XML =
  // eslint-disable-next-line no-control-regex
  /[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g;

export type ImageLayout = "wide" | "phone";

/** Width in CSS pixels: the report has its own layouts for a page, a magazine spread, and a phone. */
export function imageWidth(layout: ImageLayout, themeId: string): number {
  if (layout === "phone") return 430;
  return themeId === "editorial" ? 1080 : 800;
}

/** Runs the report in a frame outside of the view, without the buttons a picture has no use for. */
async function openReport(html: string, width: number): Promise<{ scene: HTMLElement; close: () => void }> {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.tabIndex = -1;
  frame.style.cssText = `position:fixed;left:-10000px;top:0;width:${width}px;height:10px;border:0`;
  frame.srcdoc = html;
  const loaded = new Promise((resolve) => frame.addEventListener("load", resolve, { once: true }));
  document.body.append(frame);
  await loaded;
  const page = frame.contentDocument;
  const scene = page?.querySelector<HTMLElement>(".recap-scene");
  if (!page || !scene) {
    frame.remove();
    throw new Error("没有读到报告的内容，请先重新构建报告模板");
  }
  // A scroll bar would make the report narrower than the picture.
  page.documentElement.style.overflow = "hidden";
  scene.querySelector(".recap-toolbar")?.remove();
  await page.fonts.ready;
  await Promise.all([...page.images].map((img) => img.decode().catch(() => undefined)));
  return { scene, close: () => frame.remove() };
}

/** The report as an SVG image: its own markup and its own styles, nothing converted. */
function toSvg(scene: HTMLElement, width: number, height: number): string {
  const page = scene.ownerDocument;
  const root = page.createElement("div");
  for (const style of page.querySelectorAll("style")) root.append(style.cloneNode(true));
  root.append(scene.cloneNode(true));
  const markup = new XMLSerializer().serializeToString(root).replace(NOT_XML, "");
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
    `<foreignObject width="100%" height="100%">${markup}</foreignObject></svg>`
  );
}

async function paint(image: HTMLImageElement, width: number, height: number): Promise<Blob | null> {
  for (const scale of SCALES) {
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const pen = canvas.getContext("2d");
    pen?.drawImage(image, 0, 0, canvas.width, canvas.height);
    // A canvas that is too large gives no picture instead of an error.
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    canvas.width = canvas.height = 0;
    if (blob) return blob;
  }
  return null;
}

export async function drawReport(html: string, width: number): Promise<Blob> {
  const { scene, close } = await openReport(html, width);
  try {
    const height = Math.ceil(scene.getBoundingClientRect().height);
    const image = new Image();
    image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(toSvg(scene, width, height))}`;
    await image.decode();
    const blob = await paint(image, width, height);
    if (!blob) throw new Error("报告太长，浏览器画不下。可以关掉几章，或者改成导出网页");
    return blob;
  } finally {
    close();
  }
}
