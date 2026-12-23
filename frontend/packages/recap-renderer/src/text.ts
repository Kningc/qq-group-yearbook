/** Plain-language times and per-chapter list headings for the report. */
import type { AvailabilityStatus, SceneCard } from "./contracts/scene";

/** `21` -> `晚上 9 点`; same wording as `hour_text` in backend/app/recap/wording.py. */
export function hourText(hour: number): string {
  if (hour < 6) return `凌晨 ${hour} 点`;
  if (hour < 9) return `早上 ${hour} 点`;
  if (hour < 12) return `上午 ${hour} 点`;
  if (hour === 12) return "中午 12 点";
  if (hour < 18) return `下午 ${hour - 12} 点`;
  return `晚上 ${hour - 12} 点`;
}

/** `2026-01-11` -> `1 月 11 日`, `2026-01` -> `1 月`; other labels are returned unchanged. */
export function dayText(label: string, withYear = false): string {
  const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(label);
  if (!m) return label;
  const day = m[3] ? ` ${Number(m[3])} 日` : "";
  return `${withYear ? `${m[1]} 年 ` : ""}${Number(m[2])} 月${day}`;
}

/** Whether a run of ISO dates needs years to be unambiguous. */
export function crossesYears(first = "", last = ""): boolean {
  return first.slice(0, 4) !== last.slice(0, 4);
}

export function isShown(card: SceneCard): boolean {
  return card.availability === "OK" || card.availability === "VALID_ZERO";
}

const MISSING_TEXT: Partial<Record<AvailabilityStatus, string>> = {
  MISSING_FIELD: "导出的聊天记录里没有这部分内容",
  INSUFFICIENT_SAMPLE: "这段时间说的话还不够多，看不出规律",
  NOT_APPLICABLE: "这段时间没有相关的记录",
};

/** Why a chapter is left out, in words a group member understands. */
export function missingText(status: AvailabilityStatus): string {
  return MISSING_TEXT[status] ?? "这部分还没有统计";
}

export interface ListStyle {
  heading: string;
  unit: string;
  /** `words` flows short labels in a paragraph; `ranks` is a numbered list with bars. */
  as: "ranks" | "words";
  /** Heading once the editor chose the entries of the block with this id. */
  picked?: { block: string; heading: string };
}

const LISTS: Record<string, ListStyle> = {
  "group-overview": { heading: "说话最多的群友", unit: "条", as: "ranks" },
  "member-ranking": { heading: "说话最多的群友", unit: "条", as: "ranks" },
  "topics-words": { heading: "有多少条消息提到它", unit: "条", as: "words" },
  "memes-repeats": { heading: "说得最多的短句", unit: "次", as: "ranks", picked: { block: "phrases", heading: "大家常说的短句" } },
  "emotes-stickers": { heading: "发得最多的 emoji", unit: "次", as: "words", picked: { block: "emojis", heading: "常发的 emoji" } },
  "emote-summary": { heading: "发得最多的 emoji", unit: "次", as: "words" },
  "social-network": { heading: "互动最多的两个人", unit: "次", as: "ranks" },
  "social-summary": { heading: "互动最多的两个人", unit: "次", as: "ranks" },
  "group-records": { heading: "最会打破沉默的人（安静 6 小时后先开口）", unit: "次", as: "ranks" },
  "personal-vocab": { heading: "说过多少次", unit: "次", as: "words" },
  "personal-emotes": { heading: "发得最多的 emoji", unit: "次", as: "words", picked: { block: "emojis", heading: "常发的 emoji" } },
  "personal-partners": { heading: "互动最多的群友", unit: "次", as: "ranks" },
};

export function listStyle(cardId: string, pickedBlocks: string[] = []): ListStyle {
  const style = LISTS[cardId] ?? { heading: "", unit: "", as: "ranks" };
  const chosen = style.picked && pickedBlocks.includes(style.picked.block);
  return chosen ? { ...style, heading: style.picked!.heading } : style;
}
