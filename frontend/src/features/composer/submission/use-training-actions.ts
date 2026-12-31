import { toPrimitiveString } from "@/shared/utils/format";
import { ref } from "vue";
import { useRouter } from "vue-router";
import { toast } from "vue-sonner";
import { useComposerStore } from "../store/composer";
import { usePlanOverlayStore } from "@/app/overlay";
import { useRunStore } from "@/features/cockpit";
import { useTrainingDataset } from "./use-training-dataset";

export function useTrainingActions() {
  const router = useRouter();
  const composer = useComposerStore();
  const run = useRunStore();
  const overlay = usePlanOverlayStore();
  const { ready, dataset } = useTrainingDataset();
  const showQueueModal = ref(false);
  const submitting = ref(false);

  function checkDataset() {
    if (ready.value) return true;
    const ds = dataset.value;
    overlay.show({
      status: "attention",
      title: "Captions required",
      message: ds
        ? `${ds.name} has ${ds.captioned ?? 0} of ${ds.count} images captioned. Caption all images before training.`
        : "Choose a captioned dataset before training.",
      duration: 8000,
    });
    return false;
  }

  function checkUniqueName() {
    const raw = toPrimitiveString(composer.draftValues.LORA_NAME).trim();
    if (!raw) return true;
    const target = raw.toLowerCase();
    const taken = new Set<string>();
    for (const item of run.historicalRuns) {
      if (item.lora) taken.add(item.lora.trim().toLowerCase());
    }
    if (run.run?.lora) taken.add(run.run.lora.trim().toLowerCase());
    for (const queued of run.run?.web_queue?.items ?? []) {
      if (queued.lora) taken.add(queued.lora.trim().toLowerCase());
    }
    if (!taken.has(target)) return true;
    overlay.show({
      status: "attention",
      title: "LoRA name already exists",
      message: `"${raw}" is already used by an existing, active, or queued run. Choose a unique LoRA name (e.g. "${raw}_v2") so checkpoints never collide or get deleted together.`,
      duration: 8000,
    });
    return false;
  }

  function openQueue() {
    if (checkDataset() && checkUniqueName()) showQueueModal.value = true;
  }

  async function submit(
    action: "validate" | "queue" | "start",
    ignoreWarnings = false,
  ): Promise<void> {
    const validate = action === "validate";
    const queue = action === "queue";
    if (submitting.value || (!validate && (!checkDataset() || !checkUniqueName()))) return;
    submitting.value = true;
    try {
      const { problems = [], warnings = [] } = await (validate
        ? composer.validatePlan()
        : queue
          ? composer.submitQueueTraining(ignoreWarnings)
          : composer.submitStartTraining(ignoreWarnings));
      if (problems.length || (warnings.length && !ignoreWarnings)) {
        const canProceed = !problems.length && !validate;
        overlay.show({
          status: problems.length ? "attention" : "warning",
          title: problems.length
            ? "Resolve these issues before training"
            : "Review training warnings",
          problems,
          warnings,
          duration: canProceed ? 10000 : 8000,
          ...(canProceed
            ? {
                actionLabel: queue ? "Queue Anyway" : "Start Anyway",
                onAction: () => submit(action, true),
              }
            : {}),
        });
      } else if (validate) {
        overlay.show({
          status: "success",
          title: "Plan checked",
          message: "No issues found in this training plan.",
          duration: 4000,
        });
      } else {
        toast.success(
          `${queue ? "Queued" : "Started training"} "${toPrimitiveString(composer.draftValues.LORA_NAME)}"`,
        );
        await run.pollRun();
        if (!queue) void router.push("/cockpit");
      }
    } catch (err) {
      overlay.show({
        status: "attention",
        title: validate
          ? "Plan check failed"
          : queue
            ? "Could not queue job"
            : "Could not start training",
        message: err instanceof Error ? err.message : "Training request failed",
        duration: 8000,
      });
    } finally {
      if (queue) showQueueModal.value = false;
      submitting.value = false;
    }
  }
  return { openQueue, showQueueModal, submitting, submit };
}
