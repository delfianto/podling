export interface FormStateResponse {
  kind: "standard" | "slider" | "finetune" | "edit" | (string & {});
  hidden: string[];
  disabled: string[];
  notes: Record<string, string>;
  placeholders?: Record<string, string>;
  pending?: boolean;
}

export interface PlanValidationResponse {
  ok?: boolean;
  problems?: string[];
  warnings?: string[];
  summary?: Record<string, unknown>;
}
