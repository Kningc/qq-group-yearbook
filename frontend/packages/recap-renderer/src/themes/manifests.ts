import type { ThemeManifest, ThemePosterPreset } from "../contracts/scene";
import editorialManifest from "./editorial/manifest.json";
import neonManifest from "./neon/manifest.json";
import yearbookManifest from "./yearbook/manifest.json";

interface RawThemeManifest {
  id: string;
  name: string;
  description: string;
  version: string;
  tone: string;
  metric_slots: string[];
  ai_slots: string[];
  group_scenes: string[];
  personal_scenes: string[];
  poster_presets: ThemePosterPreset[];
  tokens: {
    bg: string;
    surface: string;
    surface_alt: string;
    ink: string;
    muted: string;
    border: string;
    accent: string;
    accent_secondary: string;
    accent_soft: string;
    badge_bg: string;
    badge_text: string;
    font_heading: string;
    font_body: string;
    is_dark: boolean;
  };
}

function toThemeManifest(raw: RawThemeManifest): ThemeManifest {
  return {
    id: raw.id,
    name: raw.name,
    description: raw.description,
    version: raw.version,
    tone: raw.tone,
    metricSlots: [...raw.metric_slots],
    aiSlots: [...raw.ai_slots],
    groupScenes: [...raw.group_scenes],
    personalScenes: [...raw.personal_scenes],
    posterPresets: raw.poster_presets.map((p) => ({ ...p })),
    tokens: {
      bg: raw.tokens.bg,
      surface: raw.tokens.surface,
      surfaceAlt: raw.tokens.surface_alt,
      ink: raw.tokens.ink,
      muted: raw.tokens.muted,
      border: raw.tokens.border,
      accent: raw.tokens.accent,
      accentSecondary: raw.tokens.accent_secondary,
      accentSoft: raw.tokens.accent_soft,
      badgeBg: raw.tokens.badge_bg,
      badgeText: raw.tokens.badge_text,
      fontHeading: raw.tokens.font_heading,
      fontBody: raw.tokens.font_body,
      isDark: raw.tokens.is_dark,
    },
  };
}

export const BUILTIN_THEMES: ThemeManifest[] = [
  toThemeManifest(yearbookManifest as RawThemeManifest),
  toThemeManifest(editorialManifest as RawThemeManifest),
  toThemeManifest(neonManifest as RawThemeManifest),
];

export function resolveThemeManifest(themeId: string): ThemeManifest {
  return BUILTIN_THEMES.find((t) => t.id === themeId) ?? BUILTIN_THEMES[0];
}
