<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FolderOpen,
  Search,
  Sparkles,
  Wand2,
} from "@lucide/vue";
import { useTrainingDataset } from "../submission/use-training-dataset";
import { thumbUrl } from "@/shared/api/client";
import { BaseButton, BaseInput } from "@/shared/ui";
import { useComposerStore } from "../store/composer";
import { useSchemaStore } from "../store/schema";

const { dataset: selectedDatasetInfo, ready: isSelectedDatasetReady } = useTrainingDataset();
const router = useRouter();
const schemaStore = useSchemaStore();
const composerStore = useComposerStore();

const datasetFilter = ref("");

const filteredDatasets = computed(() => {
  const query = datasetFilter.value.trim().toLowerCase();
  if (!query) return schemaStore.datasets;
  return schemaStore.datasets.filter(
    (d) => d.name.toLowerCase().includes(query) || d.path.toLowerCase().includes(query),
  );
});
</script>

<template>
  <section class="panel p-4 flex flex-col gap-3">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 class="panel-title">Dataset and output</h2>
      <div class="w-44">
        <BaseInput v-model="datasetFilter" size="xs" placeholder="Find dataset"
          ><template #prefix><Search class="size-3.5" /></template
        ></BaseInput>
      </div>
    </div>
    <div class="max-h-[clamp(8rem,calc(100dvh-650px),30rem)] overflow-y-auto space-y-1">
      <p v-if="!filteredDatasets.length" class="py-4 text-xs text-muted">
        {{
          datasetFilter ? "No matching folders" : "Add training images to the datasets directory."
        }}
      </p>
      <BaseButton
        v-for="ds in filteredDatasets"
        :key="ds.path"
        variant="bare"
        :aria-pressed="ds.path === composerStore.imageFolder"
        :title="ds.path"
        class="dataset-row"
        @click="composerStore.selectDataset(ds.path, true)"
      >
        <img
          v-if="ds.thumbs?.[0]"
          :src="thumbUrl(ds.thumbs[0], 128)"
          loading="lazy"
          alt=""
          class="rounded size-9 object-cover"
        />
        <FolderOpen v-else class="size-5 shrink-0" />
        <span class="min-w-0 flex-1 text-left">
          <span class="block truncate text-base-content font-semibold">{{ ds.name }}</span>
          <span class="block truncate text-muted text-caption font-normal">{{ ds.path }}</span>
        </span>
        <span class="font-mono text-caption">{{ ds.captioned ?? 0 }} / {{ ds.count }}</span>
        <span class="hidden sm:inline font-normal text-caption">captioned</span>
      </BaseButton>
    </div>
    <div v-if="selectedDatasetInfo?.thumbs?.length" class="grid grid-cols-4 gap-2">
      <img
        v-for="path in selectedDatasetInfo.thumbs.slice(0, 4)"
        :key="path"
        :src="thumbUrl(path, 384)"
        class="w-full aspect-4/5 max-h-[clamp(5rem,calc(60dvh-330px),22rem)] object-cover rounded"
        alt=""
      />
    </div>
    <div
      v-if="selectedDatasetInfo && !isSelectedDatasetReady"
      class="flex items-center justify-between gap-2 text-xs text-warning"
    >
      <span
        >{{ selectedDatasetInfo.count - (selectedDatasetInfo.captioned ?? 0) }} images need
        captions</span
      >
      <BaseButton
        variant="bare"
        size="compact"
        @click="
          router.push({
            path: '/datasets',
            query: { dataset: selectedDatasetInfo?.name, tab: 'autocaption' },
          })
        "
        >Auto-Caption <ArrowRight class="size-3.5"
      /></BaseButton>
    </div>
    <!-- LoRA Name & Trigger Word Inputs -->
    <div class="grid grid-cols-1 gap-2 sm:grid-cols-2 pt-0.5 shrink-0">
      <div>
        <div class="mb-0.5 flex flex-wrap items-center justify-between">
          <label class="text-xs font-semibold text-subtle">LoRA Name</label>
          <BaseButton
            size="xs"
            variant="bare"
            class="text-primary hover:text-primary hover:bg-primary/10 px-1.5"
            title="Auto-generate from dataset name"
            @click="composerStore.autoSuggestLoraName(true)"
          >
            <template #icon-left>
              <Wand2 class="h-3 w-3" />
            </template>
            <span>Auto-name</span>
          </BaseButton>
        </div>
        <BaseInput
          :model-value="String(composerStore.draftValues.LORA_NAME ?? '')"
          placeholder="e.g. krea2_jeje_v1"
          mono
          @update:model-value="composerStore.setFieldValue('LORA_NAME', $event)"
        />
      </div>

      <div>
        <div class="mb-0.5 flex flex-wrap items-center justify-between">
          <label class="text-xs font-semibold text-subtle">Trigger Word</label>
          <BaseButton
            size="xs"
            variant="bare"
            class="text-primary hover:text-primary hover:bg-primary/10 px-1.5"
            title="Inspect tokenizer breakdown for trigger word"
            @click="composerStore.checkTriggerWord()"
          >
            <template #icon-left>
              <Sparkles class="h-3 w-3" />
            </template>
            <span>Inspect Tokenizer</span>
          </BaseButton>
        </div>
        <BaseInput
          :model-value="String(composerStore.draftValues.CAPTION_TRIGGER_WORD ?? '')"
          placeholder="e.g. jeje"
          mono
          @update:model-value="composerStore.setFieldValue('CAPTION_TRIGGER_WORD', $event)"
          @blur="composerStore.checkTriggerWord()"
          @change="composerStore.checkTriggerWord()"
        />
        <div
          v-if="composerStore.triggerCheckVerdict"
          class="mt-0.5 flex items-center gap-1.5 font-mono text-caption"
          :class="composerStore.triggerCheckVerdict.ok ? 'text-success' : 'text-warning'"
        >
          <CheckCircle2 v-if="composerStore.triggerCheckVerdict.ok" class="h-3 w-3" />
          <AlertTriangle v-else class="h-3 w-3" />
          <span class="truncate">
            {{ composerStore.triggerCheckVerdict.tokens }} token(s):
            {{ composerStore.triggerCheckVerdict.text }}
          </span>
        </div>
      </div>
    </div>
  </section>
</template>
<style scoped>
.btn.dataset-row {
  display: flex;
  width: 100%;
  height: auto;
  gap: 10px;
  padding: 8px;
}
.dataset-row[aria-pressed="true"] {
  background: color-mix(in srgb, var(--color-primary) 9%, transparent);
  border-color: color-mix(in srgb, var(--color-primary) 45%, transparent);
  color: var(--color-primary);
}
</style>
