import { computed } from "vue";
import { useAiStore } from "../../stores/ai";
import { useAiNotes } from "./useAiNotes";

/** The most the server takes in one go. */
const MOST = 80;

/** Words the AI kept without a comment on them. Reports show the comment, not the explanation. */
export function useQuips() {
  const ai = useAiStore();
  const terms = useAiNotes("term");
  const missing = computed(() =>
    [...terms.all.value.values()].filter((n) => n.keep && !n.hidden && !n.quip).map((n) => n.target_id),
  );
  return {
    missing,
    writing: computed(() => ai.starting || ai.isWriting("term")),
    write: () => ai.generate({ kind: "term", targets: missing.value.slice(0, MOST) }),
  };
}
