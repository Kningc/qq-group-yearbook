import type { CompareEvidenceRequest } from "../../shared/api/client";

/** Predicate behind one reported number; mirrors the selectors of `/api/compare/evidence`. */
export type EvidenceFilter = Pick<
  CompareEvidenceRequest,
  "member_key" | "hour" | "weekday" | "term" | "pair"
>;

export type CompareScope = "all" | "human_only" | "bot_human";

export function toCompareScope(scope: string): CompareScope {
  return scope === "human_only" || scope === "bot_human" ? scope : "all";
}
