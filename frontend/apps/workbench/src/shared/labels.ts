/** Shared Chinese labels and number formatting for history and comparison views. */

export const EXPORT_SOURCE_LABELS: Record<string, string> = {
  declared_in_file: "文件内声明",
  user_confirmed: "手工确认",
  parsed_from_dir_name: "由目录名推断",
  file_mtime: "文件修改时间",
  unknown: "来源未知",
};

export const CONFIDENCE_LABELS: Record<string, string> = {
  high: "高可信",
  inferred: "推断",
  low: "低可信",
  unknown: "未知",
};

export const JOB_TYPE_LABELS: Record<string, string> = {
  import: "导入",
};

export const JOB_STATUS_LABELS: Record<string, string> = {
  PENDING: "等待中",
  RUNNING: "进行中",
  PAUSED: "等待确认",
  SUCCEEDED: "已完成",
  FAILED: "失败",
  CANCELLED: "已取消",
};

export const FIELD_LABELS: Record<string, string> = {
  group_card: "群名片",
  nickname: "昵称",
  title: "头衔",
};

export const SCOPE_LABELS: Record<string, string> = {
  all: "全部互动",
  human_only: "只看成员之间",
  bot_human: "只看人与机器人",
};

export const WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

const MINUS = "\u2212";

function trimmed(value: number, digits: number): string {
  return Math.abs(value).toLocaleString("zh-CN", { maximumFractionDigits: digits });
}

export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "—";
  return (value < 0 ? MINUS : "") + trimmed(value, digits);
}

/** Signed number whose sign disappears when the value rounds to zero. */
export function formatSigned(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "—";
  const text = trimmed(value, digits);
  if (text === "0") return "0";
  return (value > 0 ? "+" : MINUS) + text;
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined ? "—" : `${formatNumber(value * 100, digits)}%`;
}

export function formatSignedPercent(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined ? "—" : `${formatSigned(value * 100, digits)}%`;
}

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}
