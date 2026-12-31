<script setup lang="ts">
import { onMounted } from "vue";
import WorkspaceLayout from "@/shared/layout/WorkspaceLayout.vue";
import ComposerActions from "./submission/ComposerActions.vue";
import { useWorkspaceTab } from "@/shared/navigation/use-workspace-tab";
import { useTrainingActions } from "./submission/use-training-actions";
import ComposerEssentialStudio from "./essential/ComposerEssentialStudio.vue";
import ComposerExpertTuning from "./expert/ComposerExpertTuning.vue";
import ComposerHeaderBar from "./ComposerHeaderBar.vue";
import SubmitQueueModal from "./submission/SubmitQueueModal.vue";
import { useComposerStore } from "./store/composer";
import { useSchemaStore } from "./store/schema";
import { useSystemStore } from "@/features/system";

const composerMode = useWorkspaceTab("mode", ["essential", "expert"]);
const { openQueue, showQueueModal, submitting, submit } = useTrainingActions();
const schemaStore = useSchemaStore();
const composerStore = useComposerStore();
const systemStore = useSystemStore();
onMounted(async () => {
  await Promise.all([
    schemaStore.fetchSchema(),
    schemaStore.fetchDatasets(),
    systemStore.fetchLocalBundles(),
  ]);
  if (!composerStore.family || Object.keys(composerStore.draftValues).length === 0) {
    const fam = composerStore.family || composerStore.resolvePreferredFamily();
    if (fam) {
      await composerStore.selectFamily(fam);
    }
  }
  composerStore.ensureValidDatasetSelected();
});
</script>

<template>
  <WorkspaceLayout>
    <template #toolbar><ComposerHeaderBar v-model:mode="composerMode" /></template>
    <ComposerEssentialStudio v-if="composerMode === 'essential'" />
    <ComposerExpertTuning v-else />
    <template #footer>
      <ComposerActions
        :submitting="submitting"
        @validate-plan="submit('validate')"
        @queue-run="openQueue"
        @start-run="submit('start')"
      />
    </template>
    <SubmitQueueModal
      :open="showQueueModal"
      :is-submitting="submitting"
      @confirm="submit('queue')"
      @close="showQueueModal = false"
    />
  </WorkspaceLayout>
</template>
