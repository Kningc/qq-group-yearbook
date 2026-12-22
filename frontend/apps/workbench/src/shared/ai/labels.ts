/** Chinese labels for the AI layer, shared by every place that shows a job or a section. */
import type { AiArtifactDto, AiBatchDto, AiJobResponse } from "../api/client";
import { formatNumber, formatPercent } from "../labels";

export const MODE_NAMES: Record<AiJobResponse["mode"], string> = {
  microcopy: "卡片短评",
  mapreduce: "深度叙事",
  ondemand: "按需解读",
  regenerate: "单段重写",
  vlm: "图片说明",
};

/** "深度叙事 · 12-22 17:40", or the target name when the label says more than the mode. */
export function artifactName(a: AiArtifactDto, timeZone: string): string {
  const when = new Date(a.created_at_ms).toLocaleString("zh-CN", {
    timeZone,
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  const mode = MODE_NAMES[a.mode];
  return [mode, ...(a.label === mode ? [] : [a.label]), when].join(" · ");
}

export const PHASE_NAMES: Record<string, string> = {
  map: "分期阅读",
  reduce: "汇总成稿",
  microcopy: "写短评",
  ondemand: "解读",
  section: "重写",
  theatre: "重写小剧场",
  vlm: "识别图片",
};

export const JOB_STATUS_NAMES: Record<AiJobResponse["status"], string> = {
  PENDING: "等待确认",
  RUNNING: "进行中",
  PAUSED: "等待确认",
  SUCCEEDED: "已完成",
  FAILED: "未完成",
  CANCELLED: "已取消",
};

export const BATCH_STATUS_NAMES: Record<AiBatchDto["status"], string> = {
  awaiting: "等待确认",
  running: "进行中",
  succeeded: "已完成",
  failed: "失败",
  skipped_budget: "预算不足，未发送",
};

const ERROR_NAMES: Record<string, string> = {
  TIMEOUT: "模型服务超时",
  NETWORK_ERROR: "无法连接模型服务",
  OUTPUT_TRUNCATED: "输出被截断，请调高输出上限",
  INVALID_MODEL_OUTPUT: "模型没有按要求的结构输出",
  INVALID_RESPONSE: "服务返回的格式不正确",
  RESPONSE_TOO_LARGE: "服务返回的内容过大",
  UNVERIFIED_AI_DISPATCH: "内容、模型或预算与确认时不同，没有发送。请改回原设置后重试，或重新预览",
  INTERRUPTED: "程序中途退出",
  CANCELLED: "已取消",
  BUDGET: "剩余预算不足",
  HTTP_401: "密钥无效（HTTP 401）",
  HTTP_429: "请求过多或额度不足（HTTP 429）",
};

export function batchError(code: string | null): string {
  if (!code) return "";
  const http = /^HTTP_(\d+)$/.exec(code);
  return ERROR_NAMES[code] ?? (http ? `模型服务返回 HTTP ${http[1]}` : code);
}

export function coverageText(coverage: Record<string, unknown>): string {
  if (coverage.statistics_only) return "只发送统计摘要，不发送聊天原文";
  const read = coverage.read_messages as number | undefined;
  const total = coverage.total_messages as number | undefined;
  if (read === undefined || total === undefined) return "";
  return `阅读 ${formatNumber(read)} / ${formatNumber(total)} 条有效发言（${formatPercent(
    coverage.coverage_ratio as number,
  )}）`;
}
