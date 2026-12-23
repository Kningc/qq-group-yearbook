export type AvailabilityStatus =
  | "OK"
  | "VALID_ZERO"
  | "MISSING_FIELD"
  | "INSUFFICIENT_SAMPLE"
  | "NOT_APPLICABLE"
  | "NOT_COMPUTED";

export type EvidenceTier =
  | "recorded_fact"
  | "algorithmic_inference"
  | "ai_generation"
  | "ai_interpretation"
  | "ai_creative";

export interface ThemePosterPreset {
  id: string;
  name: string;
  scope: string;
  width: number;
  height: number;
  description: string;
}

export interface ThemeTokens {
  bg: string;
  surface: string;
  surfaceAlt: string;
  ink: string;
  muted: string;
  border: string;
  accent: string;
  accentSecondary: string;
  accentSoft: string;
  badgeBg: string;
  badgeText: string;
  fontHeading: string;
  fontBody: string;
  isDark: boolean;
}

export interface ThemeManifest {
  id: string;
  name: string;
  description: string;
  version: string;
  tone: string;
  metricSlots: string[];
  aiSlots: string[];
  groupScenes: string[];
  personalScenes: string[];
  posterPresets: ThemePosterPreset[];
  tokens: ThemeTokens;
}

export interface SceneKpi {
  label: string;
  value: string;
}

export interface SceneSeriesPoint {
  label: string;
  value: number;
}

export interface SceneRankingItem {
  rank: number;
  label: string;
  value: number;
  extra?: string;
  /** What a word means in this group, or how two people get along. Written by AI. */
  note?: string;
}

export interface StickerWallItem {
  rank?: number;
  md5: string;
  count: number;
  uniqueUsers?: number;
  dataUri?: string | null;
}

export interface SceneSegmentItem {
  labelZh: string;
  startDate: string;
  endDate: string;
  avgDaily: number;
}

export interface SceneRepeatChain {
  text: string;
  length: number;
  uniqueUsers: number;
}

export interface SceneRisingTerm {
  label: string;
  delta: number;
}

export interface SceneQuoteItem {
  sender: string;
  tsLabel: string;
  text: string;
}

export interface SceneHighlightItem {
  badge: string;
  title: string;
  summary: string;
  /** The story and a comment, written by AI. */
  text?: string;
  quip?: string;
  ai?: boolean;
  quotes?: SceneQuoteItem[];
}

/** A short text written by AI, with words people really said. */
export interface SceneStory {
  title: string;
  text: string;
  quip: string;
  quotes: SceneQuoteItem[];
}

export interface BehaviorAxisItem {
  axis: string;
  title: string;
  letter: string;
  value: number;
  median: number;
  isBoundaryTie: boolean;
  leftLabel: string;
  rightLabel: string;
  formula: string;
}

export interface BehaviorCardData {
  availability: AvailabilityStatus;
  evidenceTier: EvidenceTier;
  code: string;
  hasBoundaryTie: boolean;
  axes: BehaviorAxisItem[];
  disclaimer: string;
}

export interface PersonalTrajectoryData {
  statusZh: string;
  firstDate: string;
  lastDate: string;
  maxGapDays: number;
  weeks: SceneSeriesPoint[];
}

export interface AiSceneSection {
  id: string;
  kind: string;
  slot: string;
  tier: EvidenceTier;
  title: string;
  text: string;
  quotes: SceneQuoteItem[];
  lines: { speaker: string; text: string }[];
  subject?: string | null;
  evidenceCount: number;
  evidenceLabels: string[];
  reviewed?: boolean;
  edited?: boolean;
}

export interface SceneCard {
  id: string;
  kind?: string;
  title: string;
  subtitle?: string;
  note?: string;
  aiCopy?: string;
  aiSections?: AiSceneSection[];
  /** The group's story in the first chapter. */
  story?: SceneStory | null;
  availability: AvailabilityStatus;
  evidenceTier: EvidenceTier;
  summaryText: string;
  kpis?: SceneKpi[];
  series?: SceneSeriesPoint[];
  dailySeries?: SceneSeriesPoint[];
  heatmap24x7?: number[][];
  segments?: SceneSegmentItem[];
  rankings?: SceneRankingItem[];
  risingTerms?: SceneRisingTerm[];
  repeatChains?: SceneRepeatChain[];
  stickers?: StickerWallItem[];
  highlights?: SceneHighlightItem[];
  trajectory?: PersonalTrajectoryData | null;
  behaviorCard?: BehaviorCardData | null;
  disclaimer?: string | null;
  /** Parts whose content the editor chose, so they are no longer "the most" of anything. */
  picked?: string[];
}

export interface PersonalSceneBundle {
  personId: string;
  displayName: string;
  titleSnapshot?: string | null;
  titleDisclaimer?: string | null;
  rank: number;
  validMessageCount: number;
  activeDays: number;
  longestStreakDays: number;
  peakHour: number;
  nightSharePct: number;
  behaviorCode?: string | null;
  behaviorCard?: BehaviorCardData | null;
  topWords?: string[];
  topPartner?: string | null;
  topStickers?: StickerWallItem[];
  periodLabel: string;
  periodBadge: string;
  epilogue: string;
  /** Portrait on top of the personal page. */
  intro?: SceneStory | null;
  aiSections?: AiSceneSection[];
  aiLines?: string[];
  cards: SceneCard[];
}

export interface PosterSummaryData {
  periodBadge?: string;
  validMessages?: number;
  speakerCount?: number;
  activeDays?: number;
  spanCalendarDays?: number;
  peakHour?: number;
  topSpeakers?: { name: string; count: number }[];
  topPairs?: { label: string; count: number }[];
  topWords?: string[];
  topStickers?: StickerWallItem[];
  stickersPicked?: boolean;
  highlightTitles?: string[];
  aiLines?: string[];
}

export interface SceneBundle {
  schemaVersion: string;
  planId?: string | null;
  themeId: string;
  groupTitle: string;
  subtitle?: string;
  epilogue?: string;
  periodLabel: string;
  periodMode?: string;
  periodBadge?: string;
  status?: string;
  frozen: boolean;
  sourceImportsRemoved?: boolean;
  versionPins?: Record<string, unknown>;
  privacyOptions?: Record<string, unknown>;
  cards: SceneCard[];
  personalBundles?: PersonalSceneBundle[];
  pinnedHighlights?: Record<string, unknown>[];
  embeddedAssets?: Record<string, string>;
  embeddedAssetBytes?: number;
  privacyWarnings?: string[];
  manualCopyWarnings?: string[];
  aiReviewFlags?: string[];
  aiSections?: AiSceneSection[];
  posterSummary?: PosterSummaryData;
  /** Table of contents of the group report and of the personal pages; shown unless false. */
  showContents?: boolean;
  showPersonalContents?: boolean;
  initialView?: "group" | "personal";
  initialPersonId?: string | null;
}
