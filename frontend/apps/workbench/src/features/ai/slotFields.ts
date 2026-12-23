import type { AiSlotDto } from "../../shared/api/client";

export interface NumberField {
  key: keyof Pick<
    AiSlotDto,
    | "max_input_tokens"
    | "max_output_tokens"
    | "timeout_s"
    | "concurrency"
    | "temperature"
  >;
  name: string;
  min: number;
  max: number;
  step: number | "any";
  /** An empty box is a valid answer. */
  optional?: boolean;
  hint?: string;
}

/** The limits repeat those of the API; a test compares the two. */
export const NUMBER_FIELDS: NumberField[] = [
  {
    key: "max_input_tokens",
    name: "每份最多读多少 token",
    min: 2_500,
    max: 200_000,
    step: 1,
    hint: "。实际最多用到约 2.5 万，读得再多也不会写得更好",
  },
  {
    key: "max_output_tokens",
    name: "输出上限",
    min: 100,
    max: 32_000,
    step: 1,
    hint: "。会先思考的模型（如 DeepSeek）建议 8000 以上，思考也算在内",
  },
  { key: "timeout_s", name: "超时（秒）", min: 1, max: 600, step: "any", hint: "。会先思考的模型建议 180 以上" },
  { key: "concurrency", name: "同时写几份", min: 1, max: 8, step: 1 },
  { key: "temperature", name: "温度", min: 0, max: 2, step: 0.1, optional: true, hint: "，留空不发送" },
];
export const BUDGET = { min: 2_000, max: 5_000_000 };

export const rangeText = (f: NumberField) => `${f.min} 到 ${f.max}${f.hint ?? ""}`;

/** What is wrong with a value, or null. */
export function problemOf(field: NumberField, value: unknown): string | null {
  if (value === null || value === undefined || value === "") return field.optional ? null : "要填一个数字";
  if (typeof value !== "number" || Number.isNaN(value)) return "要填一个数字";
  if (value > field.max) return `最多 ${field.max}`;
  if (value < field.min) return `最少 ${field.min}`;
  return field.step === 1 && !Number.isInteger(value) ? "要填整数" : null;
}
