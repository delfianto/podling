// AUTO-GENERATED FROM contracts/openapi.yaml — DO NOT EDIT MANUALLY.
// Regenerate with: just contracts

export interface ApiErrorResponse {
  error: string;
  outcome?: "uncertain" | null;
}

export interface ApplyJob {
  variant?: "long" | "short" | "taggy";
}

export interface CaptionApplyResponse {
  written: number;
  skipped: number;
}

export interface CaptionCancelResponse {
  cancelled: true;
}

export interface CaptionJobStatusResponse {
  id: string;
  folder: string;
  preset: string;
  trigger: string;
  status: "running" | "complete" | "failed" | "cancelled" | "interrupted";
  stage: string;
  failure: string | null;
  total: number;
  generated: number;
  failed: number;
  stage_index?: number;
  stage_count?: number;
  stage_done?: number;
  stage_total?: number;
  batch_size?: number;
  parallel_requests?: number;
  auto_apply_variant?: "long" | "short" | "taggy" | null;
  batch_index?: number;
  batch_count?: number;
  completed?: number;
  written?: number;
  skipped?: number;
  preview: Array<CaptionPreviewItem>;
}

export interface CaptionLatestJobResponse {
  job: CaptionJobStatusResponse | null;
}

export interface CaptionOptionsResponse {
  presets: Array<CaptionPresetDescriptor>;
}

export interface CaptionPresetDescriptor {
  id: string;
  label: string;
  variants: Array<"long" | "short" | "taggy">;
}

export interface CaptionPreviewItem {
  name: string;
  long: string | null;
  short: string | null;
  taggy: string | null;
  error: string | null;
}

export interface DatasetInspectionResponse {
  dataset: string;
  path: string;
  images: Array<string>;
  captioned: number;
}

export interface LocalBundleDefinition {
  family: string;
  description?: string | null;
  preferences?: Record<string, Record<string, unknown>>;
}

export interface LocalBundlesResponseModel {
  available: boolean;
  catalogPath: string | null;
  active: Array<string>;
  bundles: Record<string, LocalBundleDefinition>;
  externalRoots?: Record<string, string> | null;
}

export interface ResumeJob {
  parallel_requests?: number | null;
  auto_apply_variant?: "long" | "short" | "taggy" | null;
}

export interface StartJob {
  folder: string;
  preset: string;
  limit?: number;
  trigger?: string | null;
  batch_size?: number;
  parallel_requests?: number;
  auto_apply_variant?: "long" | "short" | "taggy" | null;
}

export interface TrainingPlanRequestModel {
  family: string;
  values: Record<string, unknown>;
  image_folder: string;
}

export interface TrainingPlanResponseModel {
  ok?: boolean | null;
  problems: Array<string>;
  warnings: Array<string>;
  summary?: Record<string, unknown> | null;
  [key: string]: unknown;
}

export interface PodlingOwnedOperations {
  getCaptioningOptions: {
    method: "GET";
    path: "/api/v1/captioning/options";
    response: CaptionOptionsResponse;
  };
  getLatestCaptioningJob: {
    method: "GET";
    path: "/api/v1/captioning/jobs/latest";
    response: CaptionLatestJobResponse;
  };
  startCaptioningJob: {
    method: "POST";
    path: "/api/v1/captioning/jobs";
    requestBody: StartJob;
    response: CaptionJobStatusResponse;
  };
  getCaptioningJobStatus: {
    method: "GET";
    path: "/api/v1/captioning/jobs/{job}";
    response: CaptionJobStatusResponse;
  };
  streamCaptioningJobEvents: {
    method: "GET";
    path: "/api/v1/captioning/jobs/{job}/events";
    response: CaptionJobStatusResponse;
  };
  cancelCaptioningJob: {
    method: "POST";
    path: "/api/v1/captioning/jobs/{job}/cancel";
    response: CaptionCancelResponse;
  };
  resumeCaptioningJob: {
    method: "POST";
    path: "/api/v1/captioning/jobs/{job}/resume";
    requestBody: ResumeJob;
    response: CaptionJobStatusResponse;
  };
  applyCaptioningJob: {
    method: "POST";
    path: "/api/v1/captioning/jobs/{job}/apply";
    requestBody: ApplyJob;
    response: CaptionApplyResponse;
  };
  getSystemLocalBundles: {
    method: "GET";
    path: "/api/v1/system/bundles";
    response: LocalBundlesResponseModel;
  };
  inspectDatasetFolder: {
    method: "GET";
    path: "/api/v1/datasets/inspect";
    response: DatasetInspectionResponse;
  };
  validateTrainingPlan: {
    method: "POST";
    path: "/api/v1/training/plan";
    requestBody: TrainingPlanRequestModel;
    response: TrainingPlanResponseModel;
  };
}
