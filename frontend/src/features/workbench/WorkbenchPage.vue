<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import WorkspaceLayout from "@/shared/layout/WorkspaceLayout.vue";
import { useWorkspaceTab } from "@/shared/navigation/use-workspace-tab";
import { useRunStore } from "@/features/cockpit";
import WorkbenchBlockProfiler from "./profiler/WorkbenchBlockProfiler.vue";
import WorkbenchBlockStudio from "./block-studio/WorkbenchBlockStudio.vue";
import WorkbenchHeaderBar from "./shared/WorkbenchHeaderBar.vue";
import WorkbenchLoraRoyale from "./royale/WorkbenchLoraRoyale.vue";
import WorkbenchMetadataInspector from "./metadata/WorkbenchMetadataInspector.vue";

const runStore = useRunStore();
const activeTool = useWorkspaceTab("tool", ["studio", "royale", "profiler", "metadata"]);
const selectedLoraPath = ref("");
const selectedCheckpoint = computed(() =>
  runStore.allCheckpoints.find((c) => c.path === selectedLoraPath.value),
);
watch(
  () => runStore.allCheckpoints,
  (checkpoints) => {
    if (!selectedCheckpoint.value) selectedLoraPath.value = checkpoints[0]?.path ?? "";
  },
  { immediate: true },
);
onMounted(() => runStore.fetchCheckpoints());
</script>

<template>
  <WorkspaceLayout>
    <template #toolbar>
      <WorkbenchHeaderBar
        :active-tool="activeTool"
        :selected-lora-path="selectedLoraPath"
        :checkpoints="runStore.allCheckpoints"
        :selected-checkpoint="selectedCheckpoint"
        @set-tool="activeTool = $event"
        @select-lora="selectedLoraPath = $event"
        @refresh-checkpoints="runStore.fetchCheckpoints()"
      />
    </template>
    <WorkbenchBlockStudio v-if="activeTool === 'studio'" :selected-lora-path="selectedLoraPath" />
    <WorkbenchLoraRoyale
      v-else-if="activeTool === 'royale'"
      :checkpoints="runStore.allCheckpoints"
    />
    <WorkbenchBlockProfiler
      v-else-if="activeTool === 'profiler'"
      :selected-lora-path="selectedLoraPath"
    />
    <WorkbenchMetadataInspector v-else :path="selectedLoraPath" />
  </WorkspaceLayout>
</template>
