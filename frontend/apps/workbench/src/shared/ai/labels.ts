/** Chinese labels for the AI layer. */
import type { AiBatchDto, AiJobResponse, AiPrivacyRiskDto, AiTone } from "../api/client";

export const TONES: { id: AiTone; name: string; use: string }[] = [
  { id: "roast", name: "损友", use: "爱吐槽，但听得出是自己人" },
  { id: "warm", name: "温和", use: "像老朋友翻旧相册" },
  { id: "plain", name: "正经", use: "讲清楚发生了什么，不抖机灵" },
];

export const KIND_NAMES: Record<string, string> = {
  moment: "名场面",
  pair: "两人关系",
  member: "人物小传",
  mbti: "MBTI",
  compare: "两期变化",
  overview: "群史",
  term: "热词和梗",
  image: "图片说明",
  report: "报告选材",
  page: "个人页",
  // Runs of earlier versions, still listed with what they cost.
  mapreduce: "深度叙事（旧版）",
  ondemand: "按需解读（旧版）",
  microcopy: "卡片短评（旧版）",
  regenerate: "单段重写（旧版）",
  vlm: "图片说明（旧版）",
};

export const STATUS_NAMES: Record<AiJobResponse["status"], string> = {
  PENDING: "没有发送",
  RUNNING: "进行中",
  PAUSED: "等你确认",
  SUCCEEDED: "已完成",
  FAILED: "没有全部完成",
  CANCELLED: "已取消",
};

const ERROR_NAMES: Record<string, string> = {
  TIMEOUT: "模型太久没有回答，超时了。可以在 AI 设置里调高超时",
  NETWORK_ERROR: "连不上模型服务",
  OUTPUT_TRUNCATED: "输出上限不够，没写完。请在 AI 设置里调高输出上限",
  THINKING_USED_OUTPUT: "模型先思考，用完了输出上限。请在 AI 设置里调高输出上限",
  INVALID_MODEL_OUTPUT: "模型没有按要求的格式回答",
  UNUSABLE_ANSWER: "写出来的内容有编造的地方，重写一次还是不行，没有采用",
  INVALID_RESPONSE: "服务返回的格式不正确",
  RESPONSE_TOO_LARGE: "服务返回的内容过大",
  UNVERIFIED_AI_DISPATCH: "数据或成员设置刚刚有变化，没有发送。请重新生成",
  AI_GRANT_NEEDED: "授权已经失效，没有发送",
  AI_DISABLED: "AI 功能关掉了，没有发送",
  INTERRUPTED: "程序中途退出",
  CANCELLED: "已取消",
  BUDGET: "到了单次用量上限",
  HTTP_401: "密钥无效（HTTP 401）",
  HTTP_402: "账户余额不足（HTTP 402）",
  HTTP_429: "请求太多或额度不足（HTTP 429）",
};

export function batchError(code: string | null): string {
  if (!code) return "";
  const http = /^HTTP_(\d+)$/.exec(code);
  return ERROR_NAMES[code] ?? (http ? `模型服务返回 HTTP ${http[1]}` : code);
}

/** The reasons behind a run that did not finish, each named once. */
export function failureReasons(batches: AiBatchDto[]): string[] {
  const open = batches.filter((b) => b.status === "failed" || b.status === "skipped_budget");
  return [...new Set(open.map((b) => batchError(b.error_code)))].filter(Boolean);
}

export const RISK_NAMES: Record<AiPrivacyRiskDto["kind"], string> = {
  contact: "像是号码、邮箱或联系方式",
  account: "像是群友的账号",
  placeholder: "像是程序内部的标记",
  invisible: "含有看不见的字符",
};

export function tokenText(tokens: number): string {
  if (tokens < 1_000) return `${Math.round(tokens)} token`;
  if (tokens < 10_000) return `${(tokens / 1_000).toFixed(1)} 千 token`;
  return `${(tokens / 10_000).toFixed(tokens < 100_000 ? 1 : 0)} 万 token`;
}

/** Rough cost before asking: chat lines, instructions, and an answer with some thinking. */
export const guessTokens = (messages: number[]) =>
  messages.reduce((sum, n) => sum + Math.min(n * 19, 24_000) + 900 + 2_000, 0);
