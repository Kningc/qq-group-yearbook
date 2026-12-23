import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { useWorkbenchStore } from "../../stores/workbench";
import { api, type MetricEnvelopeDto } from "../api/client";
import { errorText } from "../labels";

interface Options {
  enabled?: () => boolean;
}

const FILTERS = ["interaction_scope", "timezone", "start_ts_ms", "end_ts_ms", "member_keys", "elem_types"];
const filtersOf = (params: unknown) =>
  JSON.stringify(FILTERS.map((name) => (params as Record<string, unknown>)[name] ?? null));

/**
 * Read something about the current dataset. Results are cached per dataset and parameters, and late
 * answers can never replace newer ones. Turning a page keeps the old result until the new one is
 * there; changing a filter does not, because old numbers under a new filter would be wrong.
 */
export function useDatasetQuery<T, P extends object>(
  name: string,
  params: () => P,
  fetcher: (datasetId: string, params: P) => Promise<T>,
  options: Options = {},
) {
  const store = useWorkbenchStore();
  const queryKey = computed(() => [name, store.activeDatasetId, params()] as const);
  const query = useQuery<unknown, Error>({
    queryKey,
    // Read the arguments from the key, so a request always matches what it is cached under.
    queryFn: ({ queryKey: [, datasetId, p] }) => fetcher(datasetId as string, p as P),
    enabled: computed(() => Boolean(store.activeDatasetId) && (options.enabled?.() ?? true)),
    placeholderData: (previous: unknown, previousQuery?: { queryKey: readonly unknown[] }) =>
      previousQuery?.queryKey[1] === store.activeDatasetId &&
      filtersOf(previousQuery.queryKey[2]) === filtersOf(params())
        ? previous
        : undefined,
  });
  return {
    queryKey,
    data: computed(() => query.data.value as T | undefined),
    busy: query.isFetching,
    error: computed(() => (query.error.value ? errorText(query.error.value) : null)),
    reload: () => void query.refetch(),
  };
}

/** One domain of statistics under the current filters. */
export function useMetrics(domain: string) {
  const store = useWorkbenchStore();
  const query = useDatasetQuery(
    `metrics:${domain}`,
    () => ({ ...store.activeFilterParams(), include_local_assets: false }),
    (datasetId, params) => api.getMetrics(datasetId, domain, params),
  );
  const envelope = (id: string): MetricEnvelopeDto | null => query.data.value?.metrics[id] ?? null;
  return { ...query, envelope };
}
