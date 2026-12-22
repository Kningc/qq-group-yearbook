import { useWorkbenchStore } from "../../stores/workbench";

/** For pages about the whole group, where the member and type filters do not apply. */
export function useGroupFilters() {
  const store = useWorkbenchStore();
  return () => {
    const { interaction_scope, start_ts_ms, end_ts_ms, timezone } = store.activeFilterParams();
    return { interaction_scope, start_ts_ms, end_ts_ms, timezone };
  };
}
