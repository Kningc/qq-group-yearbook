import { useWorkbenchStore } from "../../stores/workbench";
import type { MemberDto } from "../api/client";

export type MemberLabel = Pick<
  MemberDto,
  "member_key" | "display_name" | "latest_title" | "is_bot_confirmed"
>;

/** Look a member up by key. `sources` are member maps that came with a response, if any. */
export function useMembers(...sources: (() => Record<string, MemberDto> | undefined)[]) {
  const store = useWorkbenchStore();
  return (key: string, fallbackName = "未知成员"): MemberLabel => {
    for (const source of sources) {
      const found = source()?.[key];
      if (found) return found;
    }
    return (
      store.memberMap[key] ?? {
        member_key: key,
        display_name: fallbackName,
        latest_title: null,
        is_bot_confirmed: false,
      }
    );
  };
}
