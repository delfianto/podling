<script setup lang="ts">
import { computed } from "vue";
import { type SchemaRow } from "@/shared/types";
import { Info } from "@lucide/vue";
import { BaseButton, BaseInput, BaseToggle } from "@/shared/ui";
import SchemaFieldActions from "./SchemaFieldActions.vue";
import SchemaCadence from "./SchemaCadence.vue";
import SchemaBlocks from "./SchemaBlocks.vue";
import SchemaChoice from "./SchemaChoice.vue";
import { formatDecimal } from "@/shared/utils/format";
import { useComposerStore } from "@/stores/composer";
import { useSystemStore } from "@/stores/system";

const props = defineProps<{
  row: SchemaRow;
  compact?: boolean;
}>();

const composerStore = useComposerStore();
const systemStore = useSystemStore();

const currentValue = computed(() => {
  const val = composerStore.draftValues[props.row.key];
  return val !== undefined ? val : (props.row.default ?? "");
});

const isDisabled = computed(() => composerStore.formState.disabled?.includes(props.row.key));

const dynamicNote = computed(() => composerStore.formState.notes?.[props.row.key] ?? "");

const isCheckboxChecked = computed(() => {
  const val = currentValue.value;
  if (typeof val === "boolean") return val;
  if (val === "true" || val === "1" || val === 1) return true;
  return false;
});

const isNumericLike = computed(() => {
  if (typeof props.row.default === "number") return true;
  const k = props.row.key;
  return (
    k.includes("DIM") ||
    k.includes("ALPHA") ||
    k.includes("EPOCHS") ||
    k.includes("LR") ||
    k.includes("RATE") ||
    k.includes("SEED") ||
    k.includes("STEPS") ||
    k.includes("BATCH") ||
    k.includes("ACCUM") ||
    k.includes("NORM") ||
    k.includes("STRENGTH") ||
    k.includes("FACTOR") ||
    k.includes("CFG") ||
    k.includes("WIDTH") ||
    k.includes("HEIGHT") ||
    k.includes("MEGAPIXELS") ||
    k.includes("TIMESTEP") ||
    k.includes("STATES")
  );
});

function updateValue(val: unknown): void {
  composerStore.setFieldValue(props.row.key, val);
}

function shortenToggleLabel(row: SchemaRow): string {
  const overrides: Record<string, string> = {
    TRAIN_SUBFOLDERS: "Train Sub-folders",
    ADAPTIVE_LR: "Adaptive LR",
    KREA2_LOSS_WATCH: "Per-Image Loss Tracking",
    KREA2_PER_IMAGE_LR: "Per-Image Adaptive LR",
    KREA2_WARMUP_LOOK: "Warm-Up Look Outliers",
    KREA2_AUTO_RECAPTION: "Auto-Recaption Stuck",
    FAMILY_FT_FUSED: "Fused Backward Gradients",
    SAVE_STATE: "Save Checkpoint State",
    SAVE_STATE_ON_TRAIN_END: "Save Final State",
    ENABLE_BUCKET: "Enable Bucketing",
    BUCKET_NO_UPSCALE: "No Upscale (Native Size)",
    ENABLE_CACHE: "Pre-Cache Latents",
    MASKED_TRAINING: "Masked Training",
    FAMILY_MP_MANUAL: "Raw Captions As-Is",
    FAMILY_MP_FACECROPS_FIRST: "Face Crops First",
    FAMILY_SUBJECT_FIX: "Fix Subject Triggers",
    FAMILY_CONCEPT_BALANCE: "Balance Subjects",
    SAMPLE_ENABLED: "Live Previews",
    __SAMPLE_LIVE: "Live Run Overrides",
    SAMPLE_AT_FIRST: "Preview Before Start",
    SAMPLE_CHECKPOINT: "Distilled Sample Model",
    H3_TREAD: "TREAD Token Routing",
    H3_CLIP_STILL: "Train Clip Still Frame",
    H3_DISTILL: "Reference Distillation",
    H3_TRAIN_REFINER: "Train Text Refiner",
    FAMILY_SLIDER_ULTRA: "Ultra Mode",
    FAMILY_FAST_ID: "Fast Identity Mode",
    FAMILY_TRAINING_ADAPTER: "Training Adapter",
    SAMPLE_STRENGTHS: "Preview at 0.5× Strength",
    MOSS_LORA_SFT: "Train Attention Only",
    FAMILY_PREVIEW_LOOK: "Base Previews SFT Look",
    FAMILY_TURBO_ON: "Turbo LoRA Previews",
  };
  if (overrides[row.key]) return overrides[row.key];

  let lbl = row.label || row.key;
  const parenIdx = lbl.indexOf("(");
  if (parenIdx > 0) {
    lbl = lbl.substring(0, parenIdx).trim();
  }
  const dashIdx = lbl.indexOf("—");
  if (dashIdx > 0) {
    lbl = lbl.substring(0, dashIdx).trim();
  }
  if (lbl.startsWith("Also ")) {
    lbl = lbl.substring(5).trim();
  }
  return lbl;
}

const displayToggleLabel = computed(() => shortenToggleLabel(props.row));
</script>

<template>
  <!-- Advisory Section Note / Callout -->
  <div v-if="row.kind === 'note'" class="flex items-start gap-2.5 text-xs text-base-content">
    <Info class="h-4 w-4 text-info shrink-0 mt-0.5" />
    <div class="space-y-0.5 min-w-0">
      <div v-if="row.label" class="font-medium text-base-content leading-relaxed">
        {{ row.label }}
      </div>
      <div v-if="row.hint" class="text-[11px] text-muted leading-relaxed">
        {{ row.hint }}
      </div>
    </div>
  </div>

  <!-- Toggle Switch -->
  <div
    v-else-if="row.kind === 'check'"
    class="relative flex items-center justify-between gap-2.5 w-full select-none"
    :class="{ 'opacity-50 pointer-events-none': isDisabled }"
  >
    <div class="flex items-center gap-2.5 min-w-0 flex-1">
      <BaseToggle
        :model-value="isCheckboxChecked"
        :disabled="isDisabled"
        :size="compact ? 'compact' : 'default'"
        @update:model-value="updateValue($event)"
      />
      <span
        class="text-xs font-semibold text-base-content leading-snug truncate cursor-pointer select-none"
        :title="row.label"
        @click="!isDisabled && updateValue(!isCheckboxChecked)"
      >
        {{ displayToggleLabel }}
      </span>
    </div>

    <SchemaFieldActions :row="row" :note="dynamicNote" />
  </div>
  <!-- Standard Label + Input / Select / Editable Combo / Cadence / Split / Blocks / Shown Control -->
  <div
    v-else
    class="relative flex flex-col justify-between h-full gap-1.5"
    :class="{ 'opacity-50 pointer-events-none': isDisabled }"
  >
    <div class="flex items-center justify-between gap-1.5">
      <label class="flex items-center gap-1.5 text-xs font-semibold text-subtle truncate">
        <span class="truncate">{{ row.label || row.key }}</span>
        <span v-if="row.suffix" class="font-mono text-[10px] text-muted shrink-0">
          ({{ row.suffix }})
        </span>
      </label>

      <SchemaFieldActions :row="row" :note="dynamicNote" />
    </div>
    <SchemaChoice
      v-if="['combo', 'choice', 'radio'].includes(row.kind ?? '') && row.choices?.length"
      :row="row"
      :current-value="currentValue"
      :is-numeric-like="isNumericLike"
      @change="updateValue"
    />
    <SchemaCadence
      v-else-if="row.kind === 'cadence'"
      :row="row"
      :current-value="currentValue"
      @change="updateValue"
    />
    <SchemaBlocks
      v-else-if="row.kind === 'blocks'"
      :row="row"
      :current-value="currentValue"
      @change="updateValue"
    />
    <!-- 4. Split / Slide Schedule Row (e.g. MOSS_LOWNOISE_PCT) -->
    <template v-else-if="row.kind === 'split'">
      <div class="flex flex-wrap items-center gap-2">
        <div class="flex items-center gap-1">
          <BaseButton
            size="xs"
            :variant="String(currentValue) === '' ? 'primary' : 'ghost'"
            :active="String(currentValue) === ''"
            @click="updateValue('')"
          >
            Auto
          </BaseButton>
          <BaseButton
            v-if="row.single"
            size="xs"
            :variant="String(currentValue) === row.single ? 'primary' : 'ghost'"
            :active="String(currentValue) === row.single"
            @click="updateValue(row.single)"
          >
            Fixed ({{ row.single }}%)
          </BaseButton>
          <BaseButton
            v-if="typeof row.default === 'string' && row.default.includes(':')"
            size="xs"
            :variant="String(currentValue) === row.default ? 'primary' : 'ghost'"
            :active="String(currentValue) === row.default"
            @click="updateValue(row.default)"
          >
            Slide ({{ row.default }})
          </BaseButton>
        </div>

        <div class="flex-1 min-w-48">
          <BaseInput
            :model-value="String(currentValue)"
            placeholder="Empty = model default (or e.g. 30:7:60:8:3)"
            mono
            @update:model-value="updateValue($event)"
          />
        </div>
      </div>
    </template>

    <!-- 6. Read-Only Shown Status /Synced Folder Row -->
    <template v-else-if="row.kind === 'shown'">
      <div
        class="flex h-8.5 items-center justify-between rounded-lg border border-hairline bg-base-100/60 px-3 font-mono text-xs text-subtle"
      >
        <span class="truncate">
          {{
            row.sets_training_folder
              ? composerStore.imageFolder || "Select dataset folder in Essential Studio"
              : String(currentValue || dynamicNote || "—")
          }}
        </span>
        <span class="badge badge-xs badge-neutral shrink-0">Synced</span>
      </div>
    </template>

    <!-- 7. Multi-line Textarea -->
    <template v-else-if="row.kind === 'text'">
      <textarea
        :value="String(currentValue)"
        :rows="row.lines || 3"
        class="textarea textarea-bordered w-full rounded-lg border-hairline-strong bg-base-100 font-mono text-xs leading-relaxed text-base-content focus:border-primary focus:outline-none"
        @input="updateValue(($event.target as HTMLTextAreaElement).value)"
      />
    </template>

    <!-- 8. Standard Entry / Folder / Path -->
    <template v-else>
      <BaseInput
        :model-value="isNumericLike ? formatDecimal(currentValue) : String(currentValue)"
        :placeholder="
          composerStore.formState.placeholders?.[row.key] || formatDecimal(row.default) || ''
        "
        :mono="isNumericLike || row.kind === 'folder' || row.kind === 'path'"
        @update:model-value="updateValue($event)"
      />
    </template>

    <!-- Inline Hint only when Explain Mode is globally activated -->
    <p
      v-if="systemStore.explainMode && row.hint"
      class="text-[11px] leading-relaxed text-muted pt-0.5"
    >
      {{ row.hint }}
    </p>
  </div>
</template>
