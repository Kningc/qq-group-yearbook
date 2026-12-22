/** Shapes of the metric payloads used on the topics page. */
export interface TrendEntry {
  term: string;
  curr_period: string;
  prev_period: string;
  curr_doc_freq: number;
  prev_doc_freq: number;
  delta_rate: number;
  growth_pct: number | null;
  sample_msg_ids: string[];
}
export interface TrendBlock {
  periods: { period: string }[];
  series: { term: string; points: { period: string; mention_rate: number }[] }[];
  rising: TrendEntry[];
  cooling: TrendEntry[];
  new_entry: TrendEntry[];
  comeback: TrendEntry[];
}
export interface NewWord {
  term: string;
  tf: number;
  unique_users: number;
  active_days: number;
}
export interface Lifecycle {
  term: string;
  first_period: string;
  peak_period: string;
  last_period: string;
  stage: string;
}
export interface TopicTrends {
  daily: TrendBlock;
  weekly: TrendBlock;
  monthly: TrendBlock;
  lifecycle: Lifecycle[];
  proper?: { candidates?: NewWord[] };
}
export interface CloudWord {
  rank: number;
  term: string;
  doc_freq: number;
}
export interface RepeatChain {
  text: string;
  length: number;
  unique_users: number;
  initiator_member_key: string;
  anchor_msg_id: string;
}
export interface NumericMeme {
  rank: number;
  number: string;
  count: number;
  unique_users: number;
  active_days: number;
  sample_msg_ids: string[];
}
