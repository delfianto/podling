import { type SchemaRow } from "@/shared/types";

const TOGGLE_LABEL_OVERRIDES: Record<string, string> = {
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

const NUMERIC_KEY_MARKERS = [
  "DIM",
  "ALPHA",
  "EPOCHS",
  "LR",
  "RATE",
  "SEED",
  "STEPS",
  "BATCH",
  "ACCUM",
  "NORM",
  "STRENGTH",
  "FACTOR",
  "CFG",
  "WIDTH",
  "HEIGHT",
  "MEGAPIXELS",
  "TIMESTEP",
  "STATES",
];

export function isCheckboxValueChecked(val: unknown): boolean {
  if (typeof val === "boolean") return val;
  return val === "true" || val === "1" || val === 1;
}

export function isNumericFieldRow(row: SchemaRow): boolean {
  if (typeof row.default === "number") return true;
  return NUMERIC_KEY_MARKERS.some((marker) => row.key.includes(marker));
}

export function shortenToggleLabel(row: SchemaRow): string {
  if (TOGGLE_LABEL_OVERRIDES[row.key]) return TOGGLE_LABEL_OVERRIDES[row.key];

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
