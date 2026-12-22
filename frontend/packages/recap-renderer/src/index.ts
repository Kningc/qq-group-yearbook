export { default as AiSectionList } from "./components/AiSectionList.vue";
export { default as BehaviorLetterCard } from "./components/BehaviorLetterCard.vue";
export { default as DailySparkChart } from "./components/DailySparkChart.vue";
export { default as HeatmapGrid } from "./components/HeatmapGrid.vue";
export { default as PosterPreviewCard } from "./components/PosterPreviewCard.vue";
export { default as StickerWall } from "./components/StickerWall.vue";
export type {
  AiSceneSection,
  AvailabilityStatus,
  BehaviorAxisItem,
  BehaviorCardData,
  EvidenceTier,
  PersonalSceneBundle,
  PersonalTrajectoryData,
  PosterSummaryData,
  SceneBundle,
  SceneCard,
  SceneHighlightItem,
  SceneKpi,
  SceneQuoteItem,
  SceneRankingItem,
  SceneRepeatChain,
  SceneRisingTerm,
  SceneSegmentItem,
  SceneSeriesPoint,
  StickerWallItem,
  ThemeManifest,
  ThemePosterPreset,
  ThemeTokens,
} from "./contracts/scene";
export { default as SceneRenderer } from "./SceneRenderer.vue";
export { BUILTIN_THEMES, resolveThemeManifest } from "./themes/manifests";
