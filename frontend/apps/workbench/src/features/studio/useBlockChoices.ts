import { keepPreviousData, useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { api, type RecapPlanDto } from "../../shared/api/client";
import { errorText } from "../../shared/labels";

/** Parts of every chapter and their candidates, for the group or for one member's page. */
export function useBlockChoices(plan: () => RecapPlanDto, memberKey: () => string | null, enabled: () => boolean) {
  const query = useQuery({
    queryKey: computed(() => ["plan-choices", plan().plan_id, plan().plan_version, plan().status, memberKey()] as const),
    queryFn: ({ queryKey: [, planId, , , member] }) => api.getPlanChoices(planId, member),
    enabled: computed(enabled),
    placeholderData: keepPreviousData,
  });
  return {
    cards: computed(() => query.data.value?.cards ?? []),
    outdated: computed(() => query.data.value?.outdated ?? false),
    loading: query.isPending,
    error: computed(() => (query.error.value ? errorText(query.error.value) : null)),
  };
}
