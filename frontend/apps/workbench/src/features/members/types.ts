/** Shapes of the metric payloads used on the members page. */
export interface PersonRow {
  rank: number;
  member_key: string;
  valid_message_count: number;
  avg_chars_per_analyzable: number;
  active_days: number;
  span_calendar_days: number;
  longest_streak_days: number;
  image_count: number;
  sticker_count: number;
  interactions_sent: number;
  interactions_recv: number;
  peak_hour: number;
  night_share: number;
}
export interface TitleSnapshot {
  holder_count: number;
  holders: { member_key: string; latest_title: string }[];
  disclaimer: string;
}
export interface WordHabit {
  member_key: string;
  eligible: boolean;
  reason: string | null;
  terms: { term: string; member_tf: number }[];
}
export type AxisKey = "EI" | "NS" | "FT" | "JP";
export interface BehaviorCard {
  member_key: string;
  code: string;
  axes: Record<AxisKey, { letter: string; value: number; median: number; is_boundary_tie: boolean }>;
}
export interface TimelineLane {
  member_key: string;
  status_zh: string;
  first_date: string;
  last_date: string;
  weekly_counts: number[];
}
