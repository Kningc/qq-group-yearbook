import { useQueryClient } from "@tanstack/vue-query";
import { ElMessage } from "element-plus";
import { api, type PinHighlightDto } from "../api/client";
import { errorText } from "../labels";
import { useWorkbenchStore } from "../../stores/workbench";
import { useDatasetQuery } from "./useDatasetQuery";

type NewPin = Parameters<typeof api.createPin>[1];

/** Excerpts collected for the report, shared by every page that can add one. */
export function usePins() {
  const store = useWorkbenchStore();
  const cache = useQueryClient();
  const { data, busy, error } = useDatasetQuery(
    "pins",
    () => ({}),
    (id): Promise<PinHighlightDto[]> => api.listPins(id),
  );

  async function change(call: (datasetId: string) => Promise<unknown>, done: string): Promise<void> {
    const datasetId = store.activeDatasetId;
    if (!datasetId) return;
    try {
      await call(datasetId);
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["pins", datasetId] }),
        cache.invalidateQueries({ queryKey: ["highlights", datasetId] }),
      ]);
      if (store.activeDatasetId === datasetId) ElMessage.success(done);
    } catch (err) {
      ElMessage.error(errorText(err));
    }
  }
  return {
    pins: data,
    busy,
    error,
    add: (pin: NewPin) => change((id) => api.createPin(id, pin), "已收藏，可以在回顾工坊里引用"),
    remove: (pinId: string) => change((id) => api.deletePin(id, pinId), "已取消收藏"),
  };
}
