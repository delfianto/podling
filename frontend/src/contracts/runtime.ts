import { z } from "zod";
import {
  type CaptionApplyResponse,
  type CaptionJobStatusResponse,
  type CaptionLatestJobResponse,
  type CaptionOptionsResponse,
  type DatasetInspectionResponse,
  type LocalBundlesResponseModel,
  type TrainingPlanResponseModel,
} from "./generated/openapi";

const CaptionVariantSchema = z.enum(["long", "short", "taggy"]);
const JobStateSchema = z.enum(["running", "complete", "failed", "cancelled", "interrupted"]);

const CaptionPresetSchema = z.object({
  id: z.string(),
  label: z.string(),
  variants: z.array(CaptionVariantSchema),
});

const CaptionOptionsSchema = z.object({
  presets: z.array(CaptionPresetSchema),
});

const CaptionPreviewItemSchema = z.object({
  name: z.string(),
  long: z.string().nullable(),
  short: z.string().nullable(),
  taggy: z.string().nullable(),
  error: z.string().nullable(),
});

const CaptionJobStatusSchema = z.object({
  id: z.string(),
  folder: z.string().optional().default(""),
  preset: z.string(),
  trigger: z.string().optional().default(""),
  status: JobStateSchema,
  stage: z.string(),
  failure: z.string().nullable(),
  total: z.number().int().min(0),
  generated: z.number().int().min(0),
  failed: z.number().int().min(0),
  stage_index: z.number().int().min(1).optional(),
  stage_count: z.number().int().min(1).optional(),
  stage_done: z.number().int().min(0).optional(),
  stage_total: z.number().int().min(0).optional(),
  batch_size: z.number().int().min(0).optional(),
  parallel_requests: z.number().int().min(1).optional(),
  auto_apply_variant: CaptionVariantSchema.nullable().optional(),
  batch_index: z.number().int().min(1).optional(),
  batch_count: z.number().int().min(1).optional(),
  completed: z.number().int().min(0).optional(),
  written: z.number().int().min(0).optional(),
  skipped: z.number().int().min(0).optional(),
  preview: z.array(CaptionPreviewItemSchema).max(12),
});

const CaptionLatestJobSchema = z.object({
  job: CaptionJobStatusSchema.nullable(),
});

const CaptionApplySchema = z.object({
  written: z.number().int().min(0),
  skipped: z.number().int().min(0),
});

const LocalBundleDefinitionSchema = z.object({
  family: z.string(),
  description: z.string().nullable().optional(),
  preferences: z.record(z.string(), z.record(z.string(), z.unknown())).default({}),
});

const LocalBundlesSchema = z.object({
  available: z.boolean(),
  catalogPath: z.string().nullable(),
  active: z.array(z.string()),
  bundles: z.record(z.string(), LocalBundleDefinitionSchema),
  externalRoots: z.record(z.string(), z.string()).nullable().optional(),
});

const DatasetInspectionSchema = z.object({
  dataset: z.string(),
  path: z.string(),
  images: z.array(z.string()).max(10000),
  captioned: z.number().int().min(0),
});

const TrainingPlanSchema = z.looseObject({
  ok: z.boolean().nullable().optional(),
  problems: z.array(z.string()),
  warnings: z.array(z.string()),
  summary: z.record(z.string(), z.unknown()).nullable().optional(),
});

export function parseCaptionOptionsResponse(raw: unknown): CaptionOptionsResponse {
  return CaptionOptionsSchema.parse(raw);
}

export function parseCaptionJobStatusResponse(raw: unknown): CaptionJobStatusResponse {
  return CaptionJobStatusSchema.parse(raw);
}

export function parseCaptionLatestJobResponse(raw: unknown): CaptionLatestJobResponse {
  return CaptionLatestJobSchema.parse(raw);
}

export function parseCaptionApplyResponse(raw: unknown): CaptionApplyResponse {
  return CaptionApplySchema.parse(raw);
}

export function parseLocalBundlesResponse(raw: unknown): LocalBundlesResponseModel {
  return LocalBundlesSchema.parse(raw);
}

export function parseDatasetInspectionResponse(raw: unknown): DatasetInspectionResponse {
  return DatasetInspectionSchema.parse(raw);
}

export function parseTrainingPlanResponse(raw: unknown): TrainingPlanResponseModel {
  const parsed = TrainingPlanSchema.parse(raw);
  if (parsed.ok === false && parsed.problems.length === 0) {
    throw new Error("Training plan validation failed");
  }
  return parsed;
}
