import { useQuery } from "@tanstack/vue-query";
import { ElMessage } from "element-plus";
import { computed } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import { api, type AiKind, type AiNoteDto, type AiNotePatchRequest } from "../api/client";
import { queryClient } from "../api/queryClient";
import { errorText } from "../labels";
import { refreshReports } from "./refresh";

type Change = Omit<AiNotePatchRequest, "kind" | "target_id">;

/** What the AI wrote about one kind of thing in the current dataset, by target. */
export function useAiNotes(kind: AiKind) {
  const store = useWorkbenchStore();
  // One request for all kinds: the list is short, and pages share it.
  const queryKey = computed(() => ["ai-notes", store.activeDatasetId] as const);
  const query = useQuery({
    queryKey,
    queryFn: ({ queryKey: [, dataset] }) => api.listAiNotes(dataset as string),
    enabled: computed(() => Boolean(store.activeDatasetId)),
  });
  const byTarget = computed(
    () =>
      new Map(
        (query.data.value ?? []).filter((n) => n.kind === kind).map((n) => [n.target_id, n]),
      ),
  );

  async function change(target: string, body: Change): Promise<AiNoteDto | null> {
    const dataset = store.activeDatasetId;
    if (!dataset) return null;
    try {
      const next = await api.changeAiNote(dataset, { kind, target_id: target, ...body });
      queryClient.setQueryData<AiNoteDto[]>(["ai-notes", dataset], (old) =>
        old?.map((n) => (n.kind === kind && n.target_id === target ? next : n)),
      );
      refreshReports();
      return next;
    } catch (err) {
      ElMessage.error(errorText(err));
      return null;
    }
  }

  return {
    /** All of them, also those the user switched back to the original. */
    all: byTarget,
    any: (target: string) => byTarget.value.get(target) ?? null,
    /** The note a page should show, or null for the page as it is without AI. */
    note: (target: string) => {
      const n = byTarget.value.get(target);
      return n && !n.hidden ? n : null;
    },
    /** Everything known about the dataset, of every kind. */
    everything: query.data,
    loading: query.isPending,
    change,
  };
}
