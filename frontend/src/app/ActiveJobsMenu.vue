<script setup lang="ts">
import { computed, inject } from "vue";
import { useRouter } from "vue-router";
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from "reka-ui";
import { Activity, Crop, Wand2 } from "@lucide/vue";
import { BaseBadge, BaseButton } from "@/shared/ui";
import { ACTIVE_CAPTION_JOB_KEY, ACTIVE_PREP_JOB_KEY } from "@/shared/navigation/workspace-bridges";
import { computeCaptionProgress } from "@/shared/utils/caption-progress";
import { useRunStore } from "@/features/cockpit";

const router = useRouter();
const runStore = useRunStore();
const captionJob = inject(
  ACTIVE_CAPTION_JOB_KEY,
  computed(() => null),
);
const captionProgress = computed(() => computeCaptionProgress(captionJob.value));
const captionProgressPct = computed(() => captionProgress.value.overallPct);
const prepJob = inject(
  ACTIVE_PREP_JOB_KEY,
  computed(() => null),
);

const trainingActive = computed(() => runStore.isActiveOrStarting);

const activeCount = computed(
  () => (trainingActive.value ? 1 : 0) + (captionJob.value ? 1 : 0) + (prepJob.value ? 1 : 0),
);

const triggerSummary = computed(() => {
  if (activeCount.value > 1) return `${activeCount.value} jobs running`;
  if (captionJob.value) {
    return `${captionJob.value.folder} · ${captionProgress.value.countSummary} (${captionProgressPct.value}%)`;
  }
  if (prepJob.value) return `Prep · ${prepJob.value.label}`;
  if (trainingActive.value) return `Training · ${runStore.run?.lora || "run"}`;
  return "";
});

function datasetName(folder: string): string {
  const cleaned = folder.replace(/\/+$/, "");
  const parts = cleaned.split("/");
  return parts[parts.length - 1] || folder;
}

function goTo(path: string, query?: Record<string, string>) {
  void router.push({ path, query });
}
</script>

<template>
  <PopoverRoot v-if="activeCount > 0">
    <PopoverTrigger as-child>
      <BaseButton
        variant="bare"
        size="square-compact"
        class="relative text-primary"
        :title="triggerSummary"
        :aria-label="triggerSummary"
      >
        <Activity class="size-4.5" />
        <span
          class="absolute top-1.5 right-1.5 size-2 rounded-full bg-primary ring-2 ring-base-200"
          aria-hidden="true"
        />
        <span v-if="activeCount > 1" class="sr-only">{{ activeCount }} jobs running</span>
      </BaseButton>
    </PopoverTrigger>

    <PopoverPortal>
      <PopoverContent
        align="end"
        :side-offset="10"
        class="panel z-50 w-96 space-y-3 p-4 text-xs"
        aria-label="Active background jobs"
      >
        <div class="flex items-center justify-between">
          <h2 class="panel-title">Running in background</h2>
          <BaseBadge variant="info" mono>{{ activeCount }} active</BaseBadge>
        </div>

        <div
          v-if="captionJob"
          class="space-y-2 rounded-md border border-hairline bg-base-100/70 p-3"
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex min-w-0 items-center gap-2">
              <Wand2 class="size-3.5 shrink-0 text-primary" />
              <span class="truncate font-semibold">Captioning · {{ captionJob.folder }}</span>
            </div>
            <BaseBadge variant="info" mono>{{ captionProgressPct }}%</BaseBadge>
          </div>
          <div class="flex items-center justify-between gap-2 text-caption text-subtle">
            <span class="truncate">{{ captionProgress.stageSummary }}</span>
            <span class="shrink-0 font-mono-num">
              {{ captionProgress.countSummary }}
              <span v-if="captionJob.failed > 0" class="text-error">
                · {{ captionJob.failed }} failed
              </span>
            </span>
          </div>
          <div class="h-1.5 w-full overflow-hidden rounded-full bg-hairline">
            <div
              class="h-full bg-primary transition-all duration-300"
              :style="{ width: `${captionProgressPct}%` }"
            />
          </div>
          <div class="flex items-center justify-between gap-2 pt-0.5 text-caption text-muted">
            <span class="truncate font-mono">{{ captionJob.preset }}</span>
            <BaseButton
              size="compact"
              variant="ghost"
              @click="
                goTo('/datasets', { tab: 'autocaption', dataset: datasetName(captionJob.folder) })
              "
            >
              Open Auto-Caption
            </BaseButton>
          </div>
        </div>

        <div v-if="prepJob" class="space-y-2 rounded-md border border-hairline bg-base-100/70 p-3">
          <div class="flex items-center justify-between gap-2">
            <div class="flex min-w-0 items-center gap-2">
              <Crop class="size-3.5 shrink-0 text-primary" />
              <span class="truncate font-semibold">Image Prep · {{ prepJob.label }}</span>
            </div>
            <BaseBadge variant="info" mono>running</BaseBadge>
          </div>
          <div class="flex justify-end">
            <BaseButton
              size="compact"
              variant="ghost"
              @click="
                goTo(
                  '/datasets',
                  prepJob.folder
                    ? { tab: 'prep', dataset: datasetName(prepJob.folder) }
                    : { tab: 'prep' },
                )
              "
            >
              Open Prep
            </BaseButton>
          </div>
        </div>

        <div
          v-if="trainingActive"
          class="space-y-2 rounded-md border border-hairline bg-base-100/70 p-3"
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex min-w-0 items-center gap-2">
              <Activity class="size-3.5 shrink-0 text-success" />
              <span class="truncate font-semibold">
                Training · {{ runStore.run?.lora || "Active run" }}
              </span>
            </div>
            <BaseBadge variant="success" mono>running</BaseBadge>
          </div>
          <div class="flex justify-end">
            <BaseButton size="compact" variant="ghost" @click="goTo('/cockpit')">
              Open Cockpit
            </BaseButton>
          </div>
        </div>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
