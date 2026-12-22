import { QueryClient } from "@tanstack/vue-query";

/**
 * One cache for everything read from the local API. Data changes only through this app, so it
 * stays valid until a mutation calls `invalidateQueries`. The API is on this machine, so requests
 * must also run while the browser reports being offline.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: Infinity,
      gcTime: 15 * 60_000,
      retry: false,
      refetchOnWindowFocus: false,
      refetchOnReconnect: false,
      networkMode: "always",
    },
  },
});
