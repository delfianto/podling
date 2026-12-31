<script setup lang="ts">
import { computed } from "vue";

import { splitSamplePrompts } from "@/shared/utils/format";
import { useComposerStore } from "@/stores/composer";

const composerStore = useComposerStore();

const samplePromptCount = computed(() => {
  return splitSamplePrompts(composerStore.draftValues.SAMPLE_PROMPT).length;
});
</script>

<template>
  <section class="panel p-4 flex flex-col gap-2">
    <div class="flex items-center justify-between">
      <label class="panel-title" for="sample-prompts">Sample prompts</label>
      <span class="text-caption text-muted"
        >Draft · {{ samplePromptCount }} {{ samplePromptCount === 1 ? "prompt" : "prompts" }}</span
      >
    </div>
    <textarea
      id="sample-prompts"
      :rows="Math.min(8, Math.max(3, samplePromptCount + 1))"
      :value="String(composerStore.draftValues.SAMPLE_PROMPT ?? '')"
      placeholder="A close-up portrait of trigger, looking at camera, neutral background...&#10;A dynamic wide shot of trigger outdoors in the city, golden hour lighting..."
      class="textarea textarea-bordered w-full grow min-h-22 lg:min-h-[clamp(5.5rem,calc(38dvh-210px),16rem)] resize-y border-hairline-strong bg-base-100 text-xs leading-relaxed text-base-content focus:border-primary p-3"
      @input="
        composerStore.setFieldValue('SAMPLE_PROMPT', ($event.target as HTMLTextAreaElement).value)
      "
    />

    <p class="text-caption text-muted">
      One prompt per line. Preview every
      {{ composerStore.draftValues.SAMPLE_EVERY_N_EPOCHS ?? 1 }}
      {{ Number(composerStore.draftValues.SAMPLE_EVERY_N_EPOCHS ?? 1) === 1 ? "epoch" : "epochs" }}.
    </p>
  </section>
</template>
