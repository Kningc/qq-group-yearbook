import { queryClient } from "../api/queryClient";

/** The words of the pages changed: reports and their candidates show them too. */
export function refreshReports(): void {
  void queryClient.invalidateQueries({ queryKey: ["plan-choices"] });
}

export function refreshAiWords(): void {
  void queryClient.invalidateQueries({ queryKey: ["ai-notes"] });
  void queryClient.invalidateQueries({ queryKey: ["ai-images"] });
  refreshReports();
}
