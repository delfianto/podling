import { type ComputedRef, type InjectionKey } from "vue";
import { type DatasetSummary } from "@/shared/types";

export interface ComposerDraftSummary {
  loraName: string;
  imageFolder: string;
  modelLabel: string;
  family: string;
  presetName: string;
  epochs: string;
  gpuIndex: number;
}

export interface CloneableHistoricalRun {
  family: string;
  image_folder?: string;
  values?: Record<string, unknown>;
  lora: string;
}

export interface ActiveCaptionJobSummary {
  id: string;
  folder: string;
  preset: string;
  status: string;
  stage: string;
  generated: number;
  failed: number;
  total: number;
  stage_index?: number;
  stage_count?: number;
  stage_done?: number;
  stage_total?: number;
  batch_index?: number;
  batch_count?: number;
  completed?: number;
  written?: number;
}

export const DATASETS_LIST_KEY: InjectionKey<ComputedRef<DatasetSummary[]>> =
  Symbol("podling.datasets");
export interface ActivePrepJobSummary {
  folder: string;
  label: string;
}

export const ACTIVE_CAPTION_JOB_KEY: InjectionKey<ComputedRef<ActiveCaptionJobSummary | null>> =
  Symbol("podling.activeCaptionJob");
export const ACTIVE_PREP_JOB_KEY: InjectionKey<ComputedRef<ActivePrepJobSummary | null>> =
  Symbol("podling.activePrepJob");
export const COMPOSER_DRAFT_SUMMARY_KEY: InjectionKey<ComputedRef<ComposerDraftSummary>> = Symbol(
  "podling.composerDraftSummary",
);
export const CLONE_RUN_TO_COMPOSER_KEY: InjectionKey<(run: CloneableHistoricalRun) => void> =
  Symbol("podling.cloneRunToComposer");
export const OPEN_BUNDLE_IN_COMPOSER_KEY: InjectionKey<
  (family: string, bundleKey: string) => Promise<void>
> = Symbol("podling.openBundleInComposer");
