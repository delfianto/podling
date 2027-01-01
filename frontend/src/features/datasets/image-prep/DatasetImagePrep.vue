<script setup lang="ts">
import { computed, ref, toRef, watch } from "vue";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Play,
  RefreshCw,
  ScanFace,
  Scissors,
} from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import { BaseBadge, BaseButton, BaseCard, BaseInput, BaseSelect, BaseToggle } from "@/shared/ui";
import BatchPrepPanel from "./BatchPrepPanel.vue";
import { useImagePrep } from "./use-image-prep";

const props = withDefaults(
  defineProps<{
    selectedFolder: string;
    entries?: CaptionEntry[];
  }>(),
  {
    entries: () => [],
  },
);

const emit = defineEmits<{
  (e: "refresh-datasets"): void;
}>();

const {
  modes,
  megapixelsList,
  faceTargets,
  faceToolsAvailable,
  faceSettings,
  faceSettingsMessage,
  savingFaceSettings,
  yoloModelDraft,
  prepInputFolder,
  selectedMode,
  selectedMp,
  selectedFace,
  facePadding,
  replaceInPlace,
  cropsOnly,
  prepSummary,
  loadingSummary,
  prepStatus,
  prepRunning,
  activeNote,
  prepLogLines,
  confirmRun,
  startingPrep,
  testingFace,
  faceTestResult,
  faceTestError,
  fetchPrepSummary,
  updateFaceSettings,
  testFaceOnImage,
  runImagePrep,
} = useImagePrep(toRef(props, "selectedFolder"), () => emit("refresh-datasets"));

const testImagePath = ref("");
watch(
  () => props.entries,
  (list) => {
    if (!list.some((item) => item.path === testImagePath.value)) {
      testImagePath.value = list[0]?.path ?? "";
    }
  },
  { immediate: true },
);

const detectorOptions = computed(() =>
  (faceSettings.value?.detectors ?? []).map(([value, label]) => ({ value, label })),
);
const identityOptions = computed(() =>
  (faceSettings.value?.identities ?? []).map(([value, label]) => ({ value, label })),
);
const faceTargetOptions = computed(() =>
  faceTargets.value.map((f) => ({
    value: f,
    label: f,
    disabled: faceSettings.value?.has_gender === false && f !== "Largest Face",
  })),
);
const existingFaceCropCount = computed(
  () => props.entries.filter((item) => /^FaceCrop_/i.test(item.name)).length,
);
const alreadyPrepared = computed(() => existingFaceCropCount.value > 0);
</script>

<template>
  <div class="flex-1 space-y-4 overflow-y-auto">
    <BatchPrepPanel @refresh-datasets="emit('refresh-datasets')" />
    <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <BaseCard
        title="Image prep"
        subtitle="Review the resize, crop and backup settings before running."
      >
        <template #icon>
          <Scissors class="size-4 shrink-0 text-primary" />
        </template>
        <template #actions>
          <BaseBadge :variant="faceToolsAvailable ? 'success' : 'neutral'" mono>
            {{ faceToolsAvailable ? "Face Detector Ready" : "Standard Resize" }}
          </BaseBadge>
        </template>

        <div class="space-y-4">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div class="sm:col-span-2">
              <label class="mb-1 block text-xs font-semibold text-subtle">
                Target Dataset Folder
              </label>
              <BaseInput v-model="prepInputFolder" mono @change="fetchPrepSummary" />
            </div>

            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Target Area (MP)</label>
              <BaseSelect
                :model-value="selectedMp"
                mono
                class="w-full"
                :options="megapixelsList.map((m) => ({ value: m, label: `${m} MP` }))"
                @update:model-value="selectedMp = String($event)"
              />
            </div>
          </div>

          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Prep Mode</label>
              <BaseSelect
                :model-value="selectedMode"
                class="w-full"
                :options="modes.map((m) => ({ value: m, label: m }))"
                @update:model-value="selectedMode = String($event)"
              />
            </div>

            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Face Target</label>
              <BaseSelect
                :model-value="selectedFace"
                class="w-full"
                :disabled="!faceToolsAvailable"
                :options="faceTargetOptions"
                @update:model-value="selectedFace = String($event)"
              />
            </div>

            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Face Padding (%)</label>
              <BaseInput
                :model-value="facePadding"
                type="number"
                mono
                :disabled="!faceToolsAvailable"
                @update:model-value="facePadding = Math.max(0, Math.min(100, Number($event) || 0))"
              />
            </div>
          </div>

          <div
            v-if="faceToolsAvailable && faceSettings"
            class="space-y-3 rounded-lg border border-hairline bg-base-200/70 p-3.5"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="flex items-center gap-1.5 text-xs font-semibold text-base-content">
                <ScanFace class="size-4 text-primary" />
                <span>Face detection &amp; identity matching</span>
              </span>
              <BaseBadge variant="neutral" size="sm" mono>
                {{ faceSettings.finder }}
              </BaseBadge>
            </div>

            <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label class="mb-1 block text-xs font-semibold text-subtle">Face Finder</label>
                <BaseSelect
                  aria-label="Face Finder"
                  :model-value="faceSettings.detector"
                  class="w-full"
                  :disabled="savingFaceSettings"
                  :options="detectorOptions"
                  @update:model-value="updateFaceSettings({ detector: String($event) })"
                />
              </div>

              <div>
                <label class="mb-1 block text-xs font-semibold text-subtle">Identity Match</label>
                <BaseSelect
                  aria-label="Identity Match"
                  :model-value="faceSettings.identity"
                  class="w-full"
                  :disabled="savingFaceSettings"
                  :options="identityOptions"
                  @update:model-value="updateFaceSettings({ identity: String($event) })"
                />
              </div>
            </div>

            <div v-if="faceSettings.detector !== 'insightface'" class="flex items-end gap-2">
              <div class="min-w-0 flex-1">
                <label class="mb-1 block text-xs font-semibold text-subtle">
                  Custom YOLO .onnx Path (blank uses default)
                </label>
                <BaseInput
                  v-model="yoloModelDraft"
                  size="compact"
                  mono
                  :placeholder="faceSettings.local_model || 'Default anime face .onnx'"
                  :disabled="savingFaceSettings"
                />
              </div>
              <BaseButton
                size="compact"
                variant="outline"
                :disabled="savingFaceSettings"
                @click="updateFaceSettings({ yolo_model: yoloModelDraft.trim() })"
              >
                Save path
              </BaseButton>
            </div>

            <p v-if="faceSettingsMessage" class="text-caption text-info">
              {{ faceSettingsMessage }}
            </p>

            <div v-if="entries.length > 0" class="space-y-2 border-t border-hairline pt-2.5">
              <div class="flex flex-wrap items-end gap-2">
                <div class="min-w-0 flex-1">
                  <label class="mb-1 block text-caption font-semibold text-muted">
                    Test face finder on one photo (writes nothing)
                  </label>
                  <BaseSelect
                    aria-label="Test photo"
                    :model-value="testImagePath"
                    size="compact"
                    class="w-full"
                    :options="entries.slice(0, 200).map((e) => ({ value: e.path, label: e.name }))"
                    @update:model-value="testImagePath = String($event)"
                  />
                </div>
                <BaseButton
                  size="compact"
                  variant="outline"
                  :disabled="testingFace || !testImagePath"
                  @click="testFaceOnImage(testImagePath)"
                >
                  <template #icon-left><ScanFace class="size-3.5" /></template>
                  <span>{{ testingFace ? "Testing..." : "Test Photo" }}</span>
                </BaseButton>
              </div>

              <p v-if="faceTestError" class="text-xs text-error" role="alert">
                {{ faceTestError }}
              </p>

              <div v-if="faceTestResult" class="space-y-2">
                <p class="text-caption text-subtle">
                  {{
                    faceTestResult.faces.length === 0
                      ? `No faces detected (${faceTestResult.finder}).`
                      : `${faceTestResult.faces.length} face(s) detected (${faceTestResult.finder}): ${faceTestResult.faces
                          .map(
                            (f, idx) =>
                              `#${idx + 1} ${f.gender} ${f.area.toLocaleString()} px${f.selected ? " (crop target)" : ""}`,
                          )
                          .join("; ")}. Green = crop target, yellow = other faces.`
                  }}
                </p>
                <img
                  v-if="faceTestResult.image"
                  :src="faceTestResult.image"
                  alt="Detected face preview"
                  class="max-h-72 w-auto rounded-lg border border-hairline bg-base-100 object-contain"
                />
              </div>
            </div>
          </div>

          <div
            class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-hairline bg-base-300/50 px-3.5 py-2.5"
          >
            <div class="flex min-w-0 flex-wrap items-center gap-4">
              <BaseToggle
                v-model="cropsOnly"
                size="compact"
                label="Add crops only (keep full photos untouched)"
              />
              <BaseToggle
                v-model="replaceInPlace"
                size="compact"
                variant="warning"
                label="Overwrite originals in-place (skip originals/ backup)"
              />
            </div>

            <BaseButton
              size="compact"
              variant="ghost"
              :disabled="loadingSummary"
              @click="fetchPrepSummary"
            >
              <template #icon-left><RefreshCw class="size-3.5" /></template>
              <span>Refresh Plan</span>
            </BaseButton>
          </div>
        </div>
      </BaseCard>

      <!-- Structured Plan Preview Card ("What Will Happen") -->
      <BaseCard v-if="prepSummary" title="Plan preview">
        <template #actions>
          <div class="flex items-center gap-1.5">
            <BaseBadge variant="primary" size="sm" mono>
              {{ prepSummary.count ?? 0 }} images
            </BaseBadge>
            <BaseBadge v-if="prepSummary.clips" variant="info" size="sm" mono>
              {{ prepSummary.clips }} clips
            </BaseBadge>
          </div>
        </template>

        <div class="space-y-3 text-xs wrap-anywhere">
          <div
            v-if="alreadyPrepared"
            class="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-warning"
          >
            <AlertTriangle class="mt-0.5 size-4 shrink-0" />
            <span>
              <strong>Already prepared:</strong> {{ existingFaceCropCount }} face crop(s) already
              exist in this folder. Re-running <strong>{{ selectedMode }}</strong> will process
              those crops again — restore from <code>originals/</code> first if you want a clean
              re-prep.
            </span>
          </div>

          <div
            v-if="prepSummary.warn"
            class="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-warning"
          >
            <AlertTriangle class="mt-0.5 size-4 shrink-0" />
            <span>{{ prepSummary.warn }}</span>
          </div>

          <ul v-if="prepSummary.lines && prepSummary.lines.length > 0" class="space-y-2">
            <li
              v-for="(line, idx) in prepSummary.lines"
              :key="idx"
              class="flex items-start gap-2 rounded-lg border border-hairline bg-base-200/80 p-3 leading-relaxed text-subtle"
            >
              <CheckCircle2 class="mt-0.5 size-4 shrink-0 text-success" />
              <span>{{ line }}</span>
            </li>
          </ul>

          <!-- Active Progress Bar -->
          <div
            v-if="prepRunning"
            class="space-y-2 rounded-lg border border-primary/30 bg-primary/10 p-3"
          >
            <div class="flex items-center justify-between font-mono-num text-xs">
              <span class="flex items-center gap-2 font-semibold text-primary">
                <Loader2 class="size-3.5 animate-spin" />
                {{ activeNote || "Preparing dataset images..." }}
              </span>
              <span v-if="prepStatus?.total" class="text-base-content">
                {{ prepStatus.done ?? 0 }} / {{ prepStatus.total }}
              </span>
            </div>
            <div class="h-2 w-full overflow-hidden rounded-full bg-base-100">
              <div
                class="h-full bg-primary transition-all duration-300"
                :style="{
                  width: prepStatus?.total
                    ? `${Math.min(100, Math.round(((prepStatus.done ?? 0) / prepStatus.total) * 100))}%`
                    : '35%',
                }"
              />
            </div>
          </div>

          <pre
            v-if="prepLogLines.length > 0"
            class="max-h-40 overflow-auto rounded-lg border border-hairline bg-base-100 p-2.5 font-mono-num text-caption whitespace-pre-wrap text-subtle"
            >{{ prepLogLines.join("\n") }}</pre>

          <!-- Two-Step Safe Execution Controls -->
          <div class="flex flex-wrap items-center justify-end gap-2 border-t border-hairline pt-3">
            <template v-if="!confirmRun">
              <BaseButton
                :variant="alreadyPrepared ? 'warning' : 'primary'"
                :disabled="prepRunning || startingPrep || !prepSummary.count"
                @click="confirmRun = true"
              >
                <template #icon-left><Play class="size-3.5 fill-current" /></template>
                <span>{{ alreadyPrepared ? "Re-run Image Prep" : "Run Image Prep" }}</span>
              </BaseButton>
            </template>
            <template v-else>
              <span class="mr-1 text-xs font-medium text-warning">
                Proceed with {{ selectedMode }} on {{ prepSummary.count ?? 0 }} images?
              </span>
              <BaseButton variant="ghost" size="compact" @click="confirmRun = false">
                Cancel
              </BaseButton>
              <BaseButton
                variant="primary"
                size="compact"
                :disabled="startingPrep"
                @click="runImagePrep"
              >
                Confirm &amp; Start
              </BaseButton>
            </template>
          </div>
        </div>
      </BaseCard>
    </div>
  </div>
</template>
