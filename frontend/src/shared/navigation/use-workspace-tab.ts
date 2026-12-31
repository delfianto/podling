import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";

// The first tab is the default and has a clean URL. Keep other workspace filters intact.
export function useWorkspaceTab<const T extends string>(key: string, tabs: readonly [T, ...T[]]) {
  const route = useRoute();
  const router = useRouter();
  return computed<T>({
    get: () => tabs.find((tab) => tab === route.query[key]) ?? tabs[0],
    set: (tab) => {
      const current = tabs.find((candidate) => candidate === route.query[key]) ?? tabs[0];
      if (tab === current) return;
      void router.push({
        query: { ...route.query, [key]: tab === tabs[0] ? undefined : tab },
        hash: route.hash,
      });
    },
  });
}
