import { computed, type ComputedRef } from "vue";
import { useAiStore } from "../../stores/ai";
import { guessTokens, tokenText } from "../../shared/ai/labels";
import { useAiNotes } from "../../shared/ai/useAiNotes";

interface Moment<T> {
  id: string;
  title: string;
  messages: number;
  raw: T;
}

/** A busy moment and a highlight of the same conversation share their words. */
export const momentTarget = (id: string) => /^(?:evt|hl)_(\d+_\d+)/.exec(id)?.[1] ?? id;

/** AI titles, stories, and ranking for a list of moments. Without them the list stays as it is. */
export function useMoments<T>(items: ComputedRef<Moment<T>[]>) {
  const ai = useAiStore();
  const notes = useAiNotes("moment");
  const wrote = (id: string) => notes.any(momentTarget(id)) !== null;
  const unread = computed(() => items.value.filter((m) => !wrote(m.id)));
  /** Hiding the words keeps the place. Dull ones go last; what nobody has read yet stays in the middle. */
  const score = (id: string) => notes.any(momentTarget(id))?.score ?? 3;
  return {
    wrote,
    unread,
    read: computed(() => items.value.some((m) => notes.note(momentTarget(m.id)))),
    titleOf: (id: string, original: string) => notes.note(momentTarget(id))?.title || original,
    sorted: computed(() => [...items.value].sort((a, b) => score(b.id) - score(a.id))),
    busy: computed(() => ai.starting || ai.isWriting("moment")),
    ask: computed(() => {
      const cost = tokenText(guessTokens(unread.value.map((m) => m.messages)));
      const left = unread.value.length < items.value.length ? "其余 " : "这 ";
      return `让 AI 整理${left}${unread.value.length} 个（约 ${cost}）`;
    }),
    write: () => ai.generate({ kind: "moment", targets: unread.value.map((m) => m.id) }),
  };
}
