<script setup lang="ts">
import { onMounted } from "vue";
import { useSystemStore } from "./store/system";
import { useRunStore } from "@/features/cockpit";
import SystemErgonomicsCard from "./SystemErgonomicsCard.vue";
import SystemHardwareTelemetryCard from "./SystemHardwareTelemetryCard.vue";
import SystemModelCatalogCard from "./SystemModelCatalogCard.vue";
import SystemResolvedPathsCard from "./SystemResolvedPathsCard.vue";

const systemStore = useSystemStore();
const runStore = useRunStore();

onMounted(async () => {
  await Promise.all([systemStore.fetchLocalBundles(), systemStore.fetchPrefs()]);
});
</script>

<template>
  <div class="h-full overflow-y-auto bg-canvas p-6">
    <div class="mx-auto max-w-6xl space-y-6">
      <h1 class="workspace-heading">System settings</h1>
      <!-- Section 1: UI Ergonomics & Density -->
      <SystemErgonomicsCard />

      <!-- Section 2: Native fizgig-docker Model Bundles (models.json) -->
      <SystemModelCatalogCard />

      <!-- Section 3: Hardware & Container Mount Telemetry -->
      <SystemHardwareTelemetryCard v-if="runStore.stats" :stats="runStore.stats" />

      <!-- Section 4: Active Fizgig Preference Paths (/api/prefs) -->
      <SystemResolvedPathsCard />
    </div>
  </div>
</template>
