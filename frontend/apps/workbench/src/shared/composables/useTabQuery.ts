import { ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

/** The open tab of a page, kept in the address so that refresh and back return to it. */
export function useTabQuery<T extends string>(ids: readonly T[], fallback: T = ids[0]) {
  const route = useRoute();
  const router = useRouter();
  const page = route.name;
  const read = (): T => {
    const value = route.query.tab as T;
    return ids.includes(value) ? value : fallback;
  };
  const tab = ref(read());
  watch(
    () => route.query.tab,
    () => {
      if (route.name === page) tab.value = read();
    },
  );
  watch(tab, (next) => {
    if (next !== read()) void router.push({ query: { ...route.query, tab: next } });
  });
  return tab;
}
