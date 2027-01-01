<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  AlertTriangle,
  BarChart3,
  Plus,
  Replace,
  Save,
  Search,
  Sparkles,
  Wand2,
} from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import { BaseButton, BaseInput, BasePillGroup } from "@/shared/ui";
import { useComposerStore } from "@/features/composer";
import VirtualDatasetGrid from "../shared/VirtualDatasetGrid.vue";
import AutoCaptionProgressCard from "../auto-caption/AutoCaptionProgressCard.vue";
import { useCaptionJob } from "../auto-caption/use-caption-job";
import CaptionEditorRow from "./CaptionEditorRow.vue";
import CaptionUtilityDrawer from "./CaptionUtilityDrawer.vue";
import {
  type CaptionFilterMode,
  type CaptionUtilityMode,
  countUncaptionedEntries,
  filterCaptionEntries,
} from "./caption-filter";
import { type ShotBalanceBucket } from "./shot-balance";
import { useBulkCaptionTools } from "./use-bulk-caption-tools";

const props = withDefaults(
  defineProps<{
    selectedFolder: string;
    entries: CaptionEntry[];
    editedCaptions: Record<string, string>;
    dirtyPaths: Set<string>;
    loading: boolean;
    savingAll?: boolean;
  }>(),
  {
    savingAll: false,
  },
);

const emit = defineEmits<{
  (e: "caption-change", payload: { path: string; value: string; original: string }): void;
  (e: "save-caption", item: CaptionEntry): void;
  (e: "save-all-dirty"): void;
  (e: "reload-captions"): void;
}>();

const composerStore = useComposerStore();

const searchQuery = ref("");
const filterMode = ref<CaptionFilterMode>("all");
const activeUtility = ref<CaptionUtilityMode>("none");
const balanceBucket = ref<ShotBalanceBucket | null>(null);
const grid = ref<InstanceType<typeof VirtualDatasetGrid>>();

const selectedFolderRef = computed(() => props.selectedFolder);
const familyRef = computed(() => composerStore.family || "krea2");

const captionJob = useCaptionJob(selectedFolderRef, () => emit("reload-captions"));
const runningCaptionJob = computed(() =>
  captionJob.job.value?.status === "running" ? captionJob.job.value : null,
);

// Keep rows fresh as captions complete/apply (without clobbering active manual drafts).
const settleTimers: Array<ReturnType<typeof setTimeout>> = [];
function clearSettleTimers(): void {
  while (settleTimers.length > 0) {
    clearTimeout(settleTimers.pop());
  }
}
function scheduleSettledReloads(): void {
  clearSettleTimers();
  for (const delay of [2000, 6000, 12000]) {
    settleTimers.push(
      setTimeout(() => {
        if (props.dirtyPaths.size === 0) emit("reload-captions");
      }, delay),
    );
  }
}
onBeforeUnmount(clearSettleTimers);

watch(
  () => [captionJob.job.value?.status, captionJob.job.value?.generated] as const,
  ([status, generated], [prevStatus, prevGenerated]) => {
    if (props.dirtyPaths.size > 0) return;
    const finished = prevStatus === "running" && (status === "complete" || status === "cancelled");
    const progressed =
      generated !== undefined && prevGenerated !== undefined && generated > prevGenerated;
    if (finished) {
      emit("reload-captions");
      // External runners/MCP call /apply shortly after status flips to complete.
      scheduleSettledReloads();
    } else if (progressed) {
      emit("reload-captions");
    }
  },
);

const {
  triggerWord,
  triggerResult,
  checkingTrigger,
  prefixText,
  suffixText,
  affixPreview,
  findText,
  replaceText,
  dryRunPreview,
  checkTriggerTokens,
  runBulkAffix,
  runFindReplace,
} = useBulkCaptionTools(selectedFolderRef, familyRef, () => emit("reload-captions"));

const uncaptionedCount = computed(() => countUncaptionedEntries(props.entries));

const filteredEntries = computed(() =>
  filterCaptionEntries(
    props.entries,
    props.editedCaptions,
    props.dirtyPaths,
    searchQuery.value,
    filterMode.value,
    balanceBucket.value,
  ),
);

watch([() => props.selectedFolder, searchQuery, filterMode, balanceBucket], () =>
  grid.value?.reset(),
);
watch(
  () => props.selectedFolder,
  () => {
    balanceBucket.value = null;
  },
);

function toggleUtility(mode: Exclude<CaptionUtilityMode, "none">) {
  activeUtility.value = activeUtility.value === mode ? "none" : mode;
}
</script>

<template>
  <div class="flex flex-1 flex-col overflow-hidden">
    <div
      class="flex flex-wrap items-center justify-between gap-2.5 border-b border-hairline bg-base-200/70 px-4 py-2"
    >
      <div class="flex flex-wrap items-center gap-2">
        <div class="w-56">
          <BaseInput v-model="searchQuery" placeholder="Filter filename or caption...">
            <template #prefix>
              <Search class="size-3.5" />
            </template>
          </BaseInput>
        </div>

        <BasePillGroup
          :model-value="filterMode"
          :options="[
            { value: 'all', label: `All (${entries.length})`, variant: 'neutral' },
            { value: 'uncaptioned', label: `Uncaptioned (${uncaptionedCount})` },
            { value: 'dirty', label: `Unsaved (${dirtyPaths.size})`, variant: 'warning' },
          ]"
          @update:model-value="(val) => (filterMode = val as CaptionFilterMode)"
        />

        <div class="flex flex-wrap items-center gap-1.5 pl-1">
          <BaseButton
            size="compact"
            :variant="activeUtility === 'autocaption' ? 'primary' : 'ghost'"
            :active="activeUtility === 'autocaption'"
            @click="toggleUtility('autocaption')"
          >
            <template #icon-left><Wand2 class="size-3.5" /></template>
            <span>Auto-Caption</span>
            <span
              v-if="runningCaptionJob && activeUtility !== 'autocaption'"
              class="ml-0.5 size-1.5 rounded-full bg-primary"
              aria-hidden="true"
            />
          </BaseButton>

          <BaseButton
            size="compact"
            :variant="activeUtility === 'balance' ? 'primary' : 'ghost'"
            :active="activeUtility === 'balance'"
            @click="toggleUtility('balance')"
          >
            <template #icon-left><BarChart3 class="size-3.5" /></template>
            <span>Shot Balance</span>
          </BaseButton>

          <BaseButton
            size="compact"
            :variant="activeUtility === 'tokens' ? 'primary' : 'ghost'"
            :active="activeUtility === 'tokens'"
            @click="toggleUtility('tokens')"
          >
            <template #icon-left><Sparkles class="size-3.5" /></template>
            <span>Token Check</span>
          </BaseButton>

          <BaseButton
            size="compact"
            :variant="activeUtility === 'affix' ? 'primary' : 'ghost'"
            :active="activeUtility === 'affix'"
            @click="toggleUtility('affix')"
          >
            <template #icon-left><Plus class="size-3.5" /></template>
            <span>Prepend / Append</span>
          </BaseButton>

          <BaseButton
            size="compact"
            :variant="activeUtility === 'replace' ? 'primary' : 'ghost'"
            :active="activeUtility === 'replace'"
            @click="toggleUtility('replace')"
          >
            <template #icon-left><Replace class="size-3.5" /></template>
            <span>Find &amp; Replace</span>
          </BaseButton>
        </div>
      </div>

      <div class="flex items-center gap-2">
        <BaseButton
          v-if="dirtyPaths.size > 0"
          variant="primary"
          :disabled="savingAll"
          @click="emit('save-all-dirty')"
        >
          <template #icon-left><Save class="size-3.5" /></template>
          <span>{{ savingAll ? "Saving..." : `Save All (${dirtyPaths.size})` }}</span>
        </BaseButton>
      </div>
    </div>

    <div
      v-if="runningCaptionJob && activeUtility !== 'autocaption'"
      class="flex flex-wrap items-center gap-3 border-b border-hairline bg-base-200/80 px-4 py-2"
    >
      <div class="min-w-0 flex-1">
        <AutoCaptionProgressCard
          :job="runningCaptionJob"
          :progress-pct="captionJob.progressPct.value"
          :status-badge-variant="captionJob.statusBadgeVariant.value"
        />
      </div>
      <div class="flex shrink-0 items-center gap-1.5">
        <BaseButton size="compact" variant="ghost" @click="activeUtility = 'autocaption'">
          Details
        </BaseButton>
        <BaseButton
          size="compact"
          variant="error"
          :disabled="captionJob.busy.value"
          @click="captionJob.runAction('cancel')"
        >
          Cancel
        </BaseButton>
      </div>
    </div>

    <CaptionUtilityDrawer
      :active-utility="activeUtility"
      :selected-folder="selectedFolder"
      :entries="entries"
      :caption-job="captionJob"
      :edited-captions="editedCaptions"
      :balance-bucket="balanceBucket"
      :dirty="dirtyPaths.size > 0"
      :family="familyRef"
      :trigger-word="triggerWord"
      :trigger-result="triggerResult"
      :checking-trigger="checkingTrigger"
      :prefix-text="prefixText"
      :suffix-text="suffixText"
      :affix-preview="affixPreview"
      :find-text="findText"
      :replace-text="replaceText"
      :dry-run-preview="dryRunPreview"
      @update:trigger-word="triggerWord = $event"
      @update:prefix-text="prefixText = $event"
      @update:suffix-text="suffixText = $event"
      @update:find-text="findText = $event"
      @update:replace-text="replaceText = $event"
      @update:balance-bucket="balanceBucket = $event"
      @check-tokens="checkTriggerTokens"
      @run-affix="runBulkAffix"
      @run-replace="runFindReplace"
      @applied="emit('reload-captions')"
    />

    <div class="flex min-h-0 flex-1 flex-col p-4">
      <div v-if="loading" class="flex h-48 items-center justify-center text-xs text-muted">
        Loading dataset images and captions...
      </div>

      <div
        v-else-if="filteredEntries.length === 0"
        class="flex h-48 flex-col items-center justify-center gap-2 text-xs text-muted"
      >
        <AlertTriangle class="size-5 text-warning" />
        <span>No matching images in this dataset filter.</span>
      </div>

      <VirtualDatasetGrid
        v-else
        ref="grid"
        :items="filteredEntries"
        mode="captions"
        v-slot="{ item }"
      >
        <CaptionEditorRow
          :key="item.path"
          :item="item"
          :value="editedCaptions[item.path] ?? item.caption ?? ''"
          :dirty="dirtyPaths.has(item.path)"
          @change="emit('caption-change', $event)"
          @save="emit('save-caption', $event)"
        />
      </VirtualDatasetGrid>
    </div>
  </div>
</template>
