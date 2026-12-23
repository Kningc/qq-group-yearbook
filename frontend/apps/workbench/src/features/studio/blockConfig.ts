import type {
  BlockCandidateDto,
  BlockChoicesDto,
  RecapBlockConfigDto,
  RecapPersonalConfigDto,
} from "../../shared/api/client";

export type BlockConfigs = Record<string, RecapBlockConfigDto>;
export type PersonalCards = NonNullable<RecapPersonalConfigDto["cards"]>;

/** Settings equal to the defaults are left out, so undoing a change leaves nothing to save. */
export function withBlock(blocks: BlockConfigs, id: string, change: RecapBlockConfigDto): BlockConfigs {
  const { enabled = true, picks = null, limit = null } = { ...blocks[id], ...change };
  const rest = Object.fromEntries(Object.entries(blocks).filter(([key]) => key !== id));
  return enabled && picks === null && limit === null ? rest : { ...rest, [id]: { enabled, picks, limit } };
}

export function withPersonalCard(
  config: RecapPersonalConfigDto,
  cardId: string,
  change: PersonalCards[string],
): RecapPersonalConfigDto {
  const { enabled = true, blocks = {} } = { ...config.cards?.[cardId], ...change };
  const cards = Object.fromEntries(Object.entries(config.cards ?? {}).filter(([key]) => key !== cardId));
  if (!enabled || Object.keys(blocks).length) cards[cardId] = { enabled, blocks };
  return { ...config, cards, picks: config.picks ?? {} };
}

/** `null` returns the block to following the ranking. */
export function withPersonalPicks(
  config: RecapPersonalConfigDto,
  memberKey: string,
  block: string,
  picks: string[] | null,
): RecapPersonalConfigDto {
  const mine = Object.fromEntries(
    Object.entries(config.picks?.[memberKey] ?? {}).filter(([key]) => key !== block),
  );
  if (picks !== null) mine[block] = picks;
  const all = Object.fromEntries(Object.entries(config.picks ?? {}).filter(([key]) => key !== memberKey));
  if (Object.keys(mine).length) all[memberKey] = mine;
  return { ...config, cards: config.cards ?? {}, picks: all };
}

export type PersonalWords = NonNullable<RecapPersonalConfigDto["words"]>[string];

/** Words on one member's page. Empty ones are left out, so clearing a field leaves nothing to save. */
export function withPersonalWords(
  config: RecapPersonalConfigDto,
  memberKey: string,
  change: PersonalWords,
): RecapPersonalConfigDto {
  const filled = (texts: Record<string, string> = {}) =>
    Object.fromEntries(Object.entries(texts).filter(([, text]) => text.trim()));
  const next = { ...config.words?.[memberKey], ...change };
  const words = { quips: filled(next.quips), remarks: filled(next.remarks), epilogue: next.epilogue ?? "" };
  const all = Object.fromEntries(Object.entries(config.words ?? {}).filter(([key]) => key !== memberKey));
  if (Object.keys(words.quips).length || Object.keys(words.remarks).length || words.epilogue.trim()) all[memberKey] = words;
  return { ...config, words: all };
}

/** What the report shows: the user's choice, or the first few of the ranking. */
export function selectedCandidates(
  block: BlockChoicesDto,
  picks: string[] | null | undefined,
): BlockCandidateDto[] {
  const all = block.candidates ?? [];
  if (!picks) return all.slice(0, block.shown);
  const wanted = new Set(picks);
  return all.filter((c) => wanted.has(c.key)).slice(0, block.shown);
}

export function blockStatus(block: BlockChoicesDto, config: RecapBlockConfigDto | undefined): string {
  if (block.kind === "switch") return "";
  if (!block.candidates?.length) return "没有内容";
  if (block.kind === "top") return "";
  const count = selectedCandidates(block, config?.picks).length;
  if (!config?.picks) return `自动，前 ${count} 个`;
  return count ? `选了 ${count} 个` : "一个都不放";
}

/** A chapter whose parts are all off and that has no text of its own is left out of the report. */
export function allOff(blocks: BlockChoicesDto[], configs: BlockConfigs): boolean {
  return blocks.length > 0 && blocks.every((b) => configs[b.id]?.enabled === false);
}
