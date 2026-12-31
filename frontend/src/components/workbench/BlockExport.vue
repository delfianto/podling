<script setup lang="ts">
import { ref, watch } from "vue";
import { Save } from "@lucide/vue";
import { toast } from "vue-sonner";
import { apiPost } from "@/api/client";
import { BaseButton, BaseInput, BaseToggle } from "@/components/common";
import { useRunStore } from "@/stores/run";
import { type StudioBlockItem } from "@/utils/block-layout";
const props = defineProps<{
  selectedLoraPath: string;
  family: string;
  blocks: StudioBlockItem[];
  loading: boolean;
}>();
const runStore = useRunStore();
const outputPath = ref<string>("");
const overwriteExisting = ref<boolean>(false);
const saving = ref<boolean>(false);

watch(
  () => props.selectedLoraPath,
  (path) => {
    outputPath.value = path.replace(/\.safetensors$/i, "_eq.safetensors");
    overwriteExisting.value = false;
  },
  { immediate: true },
);
async function exportWeights(): Promise<void> {
  if (!props.selectedLoraPath) {
    toast.error("Select a source LoRA checkpoint first");
    return;
  }
  const out = outputPath.value.trim();
  if (!out.toLowerCase().endsWith(".safetensors")) {
    toast.error("Output filename must end in .safetensors");
    return;
  }
  saving.value = true;
  try {
    const weightsMap: Record<string, number> = {};
    for (const blk of props.blocks) {
      weightsMap[blk.id] = blk.weight;
    }
    const res = await apiPost<{ ok?: boolean; exists?: boolean }>("/api/studio/save", {
      out,
      overwrite: overwriteExisting.value,
      include_donor: false,
      state: {
        primary: props.selectedLoraPath,
        family: props.family,
        blocks: weightsMap,
      },
    });
    if (res.exists && !overwriteExisting.value) {
      toast.warning("Output file already exists — enable Overwrite if you wish to replace it.");
      return;
    }
    toast.success(`Requested block-weighted export to ${out}`);
    await runStore.fetchCheckpoints();
  } catch (err) {
    toast.error(err instanceof Error ? err.message : "Failed to save block-weighted LoRA");
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <div class="space-y-2.5 border-t border-hairline pt-3">
    <div>
      <label class="mb-1 block text-caption font-semibold text-subtle"> Output path </label>
      <BaseInput
        v-model="outputPath"
        size="compact"
        mono
        placeholder="/workspace/output_loras/model_eq.safetensors"
      />
    </div>

    <BaseToggle
      v-model="overwriteExisting"
      size="compact"
      label="Allow overwriting existing file"
    />

    <BaseButton
      variant="primary"
      class="w-full"
      :disabled="loading || saving || !selectedLoraPath"
      @click="exportWeights"
    >
      <template #icon-left><Save class="h-4 w-4" /></template>
      <span>{{ saving ? "Exporting..." : "Export weighted LoRA" }}</span>
    </BaseButton>
  </div>
</template>
