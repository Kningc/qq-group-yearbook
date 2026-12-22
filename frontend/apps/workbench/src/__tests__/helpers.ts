import { DOMWrapper } from "@vue/test-utils";

type Scope = Pick<DOMWrapper<Element>, "findAll">;

/** Drawers are attached to the page body, outside the component that opened them. */
export const page = () => new DOMWrapper(document.body);

/** The first button whose text contains `text`, in the component or in a drawer it opened. */
export function button(scope: Scope, text: string): DOMWrapper<Element> {
  const found = [scope, page()]
    .flatMap((s) => s.findAll("button"))
    .find((b) => b.text().includes(text));
  if (!found) throw new Error(`no button: ${text}`);
  return found;
}
export async function openTab(scope: Scope, text: string): Promise<void> {
  const found = scope.findAll('[role="tab"]').find((t) => t.text().includes(text));
  if (!found) throw new Error(`no tab: ${text}`);
  await found.trigger("click");
}
/** Choose one option of a segmented control. */
export async function choose(scope: Scope, text: string): Promise<void> {
  const found = scope.findAll(".el-segmented__item").find((i) => i.text().includes(text));
  if (!found) throw new Error(`no option: ${text}`);
  await found.get("input").trigger("change");
}
/** Short confirmations are shown on the page body, outside the mounted component. */
export const toasts = (): string => document.body.textContent ?? "";
