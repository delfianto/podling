<script setup lang="ts">
import { computed, ref } from "vue";
import { Check, Code2, Copy, ListFilter } from "@lucide/vue";
import { BasePillGroup } from "@/shared/ui";
import { formatDecimal, splitSamplePrompts } from "@/shared/utils/format";

const props = defineProps<{
  values: Record<string, unknown> | null;
  label?: string;
}>();

const viewMode = ref<"formatted" | "raw">("formatted");
const copied = ref(false);
let copyTimer: ReturnType<typeof setTimeout> | null = null;

interface SpecEntry {
  key: string;
  label: string;
  value: unknown;
  kind: "text" | "bool" | "mono" | "prompts";
}

interface SpecGroup {
  id: string;
  title: string;
  entries: SpecEntry[];
}

const KEY_LABELS: Record<string, string> = {
  LORA_NAME: "LoRA Name",
  LORA_OUTPUT_DIR: "Output Dir",
  FAMILY_KIND: "Kind",
  NETWORK_TYPE: "Network Type",
  LOKR_FACTOR: "LoKr Factor",
  RESUME_TRAINING: "Resume From",
  MAX_TRAIN_EPOCHS: "Epochs",
  LEARNING_RATE: "Learning Rate",
  NETWORK_DIM: "Rank (Dim)",
  NETWORK_ALPHA: "Alpha",
  BATCH_SIZE: "Batch Size",
  GRADIENT_ACCUMULATION: "Grad Accum",
  DATASET_MEGAPIXELS: "Megapixels",
  STAGE_MP: "Stage MP",
  STAGE_UNTIL: "Stage Until",
  SEED: "Seed",
  OPTIMIZER_TYPE: "Optimizer",
  OPTIMIZER_ARGS: "Optimizer Args",
  LR_SCHEDULER: "Scheduler",
  LR_WARMUP_STEPS: "Warmup Steps",
  MAX_GRAD_NORM: "Max Grad Norm",
  ADAPTIVE_LR: "Adaptive LR",
  ADAPTIVE_LR_MIN: "Adaptive LR Min",
  ADAPTIVE_LR_MAX: "Adaptive LR Max",
  FAMILY_EMA: "EMA",
  SAVE_EVERY_N_EPOCHS: "Save Every",
  SAVE_LATER: "Save Later",
  SAVE_UNTIL_EPOCH: "Save Until Epoch",
  SAVE_EVERY_AFTER: "Save Every After",
  SAVE_STATE: "Save State",
  SAVE_STATE_ON_TRAIN_END: "Save State at End",
  KEEP_LAST_N_STATES: "Keep Last States",
  ENABLE_BUCKET: "Bucketing",
  BUCKET_NO_UPSCALE: "No Upscale",
  ENABLE_CACHE: "Cache Latents/TE",
  DATASET_CAPTION_EXT: "Caption Ext",
  CAPTION_TRIGGER_WORD: "Trigger Word",
  CAPTION_DROPOUT: "Caption Dropout",
  MULTI_CAPTION: "Multi-Caption",
  TRAIN_SUBFOLDERS: "Train Subfolders",
  TRAIN_SUBFOLDER_REPEATS: "Subfolder Repeats",
  MASKED_TRAINING: "Masked Training",
  MASK_FLOOR: "Mask Floor",
  MASK_PRIOR: "Mask Prior",
  BACKGROUND_KEPT: "Background Kept",
  SAMPLE_ENABLED: "Samples",
  SAMPLE_EVERY_N_EPOCHS: "Sample Every",
  SAMPLE_AT_FIRST: "Sample at Start",
  SAMPLE_LATER: "Sample Later",
  SAMPLE_UNTIL_EPOCH: "Sample Until Epoch",
  SAMPLE_EVERY_AFTER: "Sample Every After",
  SAMPLE_WIDTH: "Width",
  SAMPLE_HEIGHT: "Height",
  SAMPLE_STEPS: "Steps",
  SAMPLE_CFG_SCALE: "CFG",
  SAMPLE_SEED: "Sample Seed",
  FAMILY_TURBO_STRENGTH: "Turbo Strength",
  SAMPLE_NEGATIVE: "Negative Prompt",
  SAMPLE_PROMPT: "Sample Prompts",
  BLOCKS_SWAP: "Block Swap",
  SWAP_RING_SIZE: "Swap Ring",
  FAMILY_PRECISION: "Precision",
  COMPILE_BLOCKS: "Compile Blocks",
  NATIVE_GQA: "Native GQA",
};

const GROUP_DEFS: Array<{ id: string; title: string; keys: string[] }> = [
  {
    id: "run",
    title: "Run",
    keys: [
      "LORA_NAME",
      "FAMILY_KIND",
      "NETWORK_TYPE",
      "LOKR_FACTOR",
      "LORA_OUTPUT_DIR",
      "RESUME_TRAINING",
    ],
  },
  {
    id: "training",
    title: "Training",
    keys: [
      "MAX_TRAIN_EPOCHS",
      "LEARNING_RATE",
      "NETWORK_DIM",
      "NETWORK_ALPHA",
      "BATCH_SIZE",
      "GRADIENT_ACCUMULATION",
      "DATASET_MEGAPIXELS",
      "STAGE_MP",
      "STAGE_UNTIL",
      "SEED",
    ],
  },
  {
    id: "optimizer",
    title: "Optimizer & Schedule",
    keys: [
      "OPTIMIZER_TYPE",
      "OPTIMIZER_ARGS",
      "LR_SCHEDULER",
      "LR_WARMUP_STEPS",
      "MAX_GRAD_NORM",
      "FAMILY_EMA",
      "ADAPTIVE_LR",
      "ADAPTIVE_LR_MIN",
      "ADAPTIVE_LR_MAX",
    ],
  },
  {
    id: "saving",
    title: "Checkpoints & State",
    keys: [
      "SAVE_EVERY_N_EPOCHS",
      "SAVE_LATER",
      "SAVE_UNTIL_EPOCH",
      "SAVE_EVERY_AFTER",
      "SAVE_STATE",
      "SAVE_STATE_ON_TRAIN_END",
      "KEEP_LAST_N_STATES",
    ],
  },
  {
    id: "dataset",
    title: "Dataset & Captions",
    keys: [
      "ENABLE_BUCKET",
      "BUCKET_NO_UPSCALE",
      "ENABLE_CACHE",
      "DATASET_CAPTION_EXT",
      "CAPTION_TRIGGER_WORD",
      "CAPTION_DROPOUT",
      "MULTI_CAPTION",
      "TRAIN_SUBFOLDERS",
      "TRAIN_SUBFOLDER_REPEATS",
      "MASKED_TRAINING",
      "MASK_FLOOR",
      "MASK_PRIOR",
      "BACKGROUND_KEPT",
    ],
  },
  {
    id: "samples",
    title: "Samples & Previews",
    keys: [
      "SAMPLE_ENABLED",
      "SAMPLE_EVERY_N_EPOCHS",
      "SAMPLE_AT_FIRST",
      "SAMPLE_WIDTH",
      "SAMPLE_HEIGHT",
      "SAMPLE_STEPS",
      "SAMPLE_CFG_SCALE",
      "SAMPLE_SEED",
      "FAMILY_TURBO_STRENGTH",
      "SAMPLE_NEGATIVE",
      "SAMPLE_PROMPT",
    ],
  },
  {
    id: "perf",
    title: "Performance",
    keys: ["BLOCKS_SWAP", "SWAP_RING_SIZE", "FAMILY_PRECISION", "COMPILE_BLOCKS", "NATIVE_GQA"],
  },
];

function isEmptyValue(val: unknown): boolean {
  return val === null || val === undefined || val === "";
}

function humanizeKey(key: string): string {
  return (
    KEY_LABELS[key] ??
    key
      .replace(/^FAMILY_/, "")
      .replace(/^KREA2_/, "")
      .replace(/_/g, " ")
      .toLowerCase()
      .replace(/\b\w/g, (ch) => ch.toUpperCase())
  );
}

const NUMERIC_STRING_RE = /^[+-]?\d+(\.\d+)?(?:e[+-]?\d+)?$/i;

function formatEntry(key: string, value: unknown): SpecEntry {
  if (key === "SAMPLE_PROMPT") {
    return { key, label: humanizeKey(key), value, kind: "prompts" };
  }
  if (typeof value === "boolean") {
    return { key, label: humanizeKey(key), value, kind: "bool" };
  }
  if (
    typeof value === "number" ||
    (typeof value === "string" && NUMERIC_STRING_RE.test(value.trim()))
  ) {
    return { key, label: humanizeKey(key), value, kind: "mono" };
  }
  return { key, label: humanizeKey(key), value, kind: "text" };
}

function formatScalar(val: unknown): string {
  if (typeof val === "number") return formatDecimal(val);
  if (typeof val === "string") {
    const trimmed = val.trim();
    return NUMERIC_STRING_RE.test(trimmed) ? formatDecimal(trimmed) : val;
  }
  return JSON.stringify(val);
}

const groups = computed<SpecGroup[]>(() => {
  const vals = props.values;
  if (!vals) return [];

  const assigned = new Set<string>();
  const result: SpecGroup[] = [];

  for (const def of GROUP_DEFS) {
    const entries: SpecEntry[] = [];
    for (const key of def.keys) {
      if (!(key in vals)) continue;
      assigned.add(key);
      const val = vals[key];
      if (isEmptyValue(val)) continue;
      entries.push(formatEntry(key, val));
    }
    if (entries.length > 0) {
      result.push({ id: def.id, title: def.title, entries });
    }
  }

  const extraEntries: SpecEntry[] = [];
  for (const key of Object.keys(vals).toSorted()) {
    if (assigned.has(key) || key.startsWith("_")) continue;
    const val = vals[key];
    // Hide default/inactive toggles in the overflow bucket to keep it scannable.
    if (isEmptyValue(val) || val === false) continue;
    extraEntries.push(formatEntry(key, val));
  }
  if (extraEntries.length > 0) {
    result.push({ id: "other", title: "Other Active Options", entries: extraEntries });
  }

  return result;
});

const rawJson = computed(() => (props.values ? JSON.stringify(props.values, null, 2) : ""));
const promptLines = computed(() => splitSamplePrompts(props.values?.SAMPLE_PROMPT));

async function copyRawJson(): Promise<void> {
  if (!rawJson.value || typeof navigator === "undefined" || !navigator.clipboard) return;
  try {
    await navigator.clipboard.writeText(rawJson.value);
    copied.value = true;
    if (copyTimer) clearTimeout(copyTimer);
    copyTimer = setTimeout(() => {
      copied.value = false;
      copyTimer = null;
    }, 1500);
  } catch {
    // Ignore clipboard errors
  }
}
</script>

<template>
  <div class="flex flex-1 flex-col overflow-hidden bg-base-100">
    <div
      class="flex items-center justify-between gap-2 border-b border-hairline bg-base-200/50 px-3 py-1.5"
    >
      <span class="truncate font-sans text-xs font-medium text-base-content">
        <template v-if="label"> Launch Spec · {{ label }} </template>
        <template v-else> Launch Configuration </template>
      </span>

      <div class="flex shrink-0 items-center gap-2">
        <button
          v-if="viewMode === 'raw' && rawJson"
          type="button"
          class="btn btn-xs btn-ghost border border-hairline bg-base-200 gap-1 px-2"
          @click="copyRawJson"
        >
          <Check v-if="copied" class="h-3 w-3 text-success" />
          <Copy v-else class="h-3 w-3" />
          <span>{{ copied ? "Copied" : "Copy" }}</span>
        </button>

        <BasePillGroup
          :model-value="viewMode"
          :options="[
            { value: 'formatted', label: 'Formatted', icon: ListFilter },
            { value: 'raw', label: 'Raw JSON', icon: Code2 },
          ]"
          @update:model-value="(val) => (viewMode = val as 'formatted' | 'raw')"
        />
      </div>
    </div>

    <div
      v-if="!values || Object.keys(values).length === 0"
      class="p-6 text-center text-xs text-muted"
    >
      No active run configuration. Hardware in standby.
    </div>

    <div v-else-if="viewMode === 'raw'" class="flex-1 overflow-y-auto p-3 font-mono text-caption">
      <pre class="whitespace-pre-wrap text-subtle">{{ rawJson }}</pre>
    </div>

    <div v-else class="flex-1 space-y-3 overflow-y-auto p-3">
      <section
        v-for="group in groups"
        :key="group.id"
        class="overflow-hidden rounded-md border border-hairline bg-base-200/30"
      >
        <header
          class="border-b border-hairline bg-base-200/60 px-3 py-1 text-caption font-semibold uppercase tracking-wide text-muted"
        >
          {{ group.title }}
        </header>

        <dl class="divide-y divide-hairline/60 text-xs">
          <div
            v-for="entry in group.entries"
            :key="entry.key"
            class="grid gap-1 px-3 py-1.5"
            :class="
              entry.kind === 'prompts'
                ? 'grid-cols-1'
                : 'grid-cols-[minmax(0,11rem)_minmax(0,1fr)] items-baseline gap-3'
            "
          >
            <dt class="truncate text-muted" :title="entry.key">{{ entry.label }}</dt>

            <dd v-if="entry.kind === 'prompts'" class="space-y-1 pt-0.5">
              <div
                v-for="(prompt, idx) in promptLines"
                :key="idx"
                class="rounded border border-hairline bg-base-100 px-2 py-1 font-mono text-caption leading-relaxed text-base-content"
              >
                <span class="mr-1.5 text-muted">#{{ idx + 1 }}</span>{{ prompt }}
              </div>
            </dd>

            <dd v-else-if="entry.kind === 'bool'">
              <span
                class="inline-flex items-center rounded px-1.5 py-0.5 font-mono text-caption font-medium"
                :class="entry.value ? 'bg-success/15 text-success' : 'bg-base-300/70 text-muted'"
              >
                {{ entry.value ? "On" : "Off" }}
              </span>
            </dd>

            <dd v-else-if="entry.kind === 'mono'" class="font-mono-num text-base-content break-all">
              {{ formatScalar(entry.value) }}
            </dd>

            <dd v-else class="text-base-content wrap-break-word">
              {{ formatScalar(entry.value) }}
            </dd>
          </div>
        </dl>
      </section>
    </div>
  </div>
</template>
