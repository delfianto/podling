import { ref, type ComputedRef, type Ref } from "vue";
import { toast } from "vue-sonner";
import { apiPost } from "@/shared/api/client";

export function useBulkCaptionTools(
  selectedFolder: Ref<string>,
  family: ComputedRef<string>,
  onReload: () => void,
) {
  const triggerWord = ref("");
  const triggerResult = ref<Record<string, unknown> | null>(null);
  const checkingTrigger = ref(false);

  const prefixText = ref("");
  const suffixText = ref("");
  const affixPreview = ref<{ changed?: number; note?: string } | null>(null);

  const findText = ref("");
  const replaceText = ref("");
  const dryRunPreview = ref<{ changed?: number; note?: string } | null>(null);

  async function checkTriggerTokens(): Promise<void> {
    if (!triggerWord.value.trim()) return;
    checkingTrigger.value = true;
    try {
      triggerResult.value = await apiPost<Record<string, unknown>>("/api/captions/trigger_check", {
        word: triggerWord.value.trim(),
        trigger: triggerWord.value.trim(),
        family: family.value || "krea2",
        folder: selectedFolder.value,
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Trigger check failed");
    } finally {
      checkingTrigger.value = false;
    }
  }

  async function runBulkAffix(apply: boolean): Promise<void> {
    if (!selectedFolder.value || (!prefixText.value.trim() && !suffixText.value.trim())) return;
    try {
      const res = await apiPost<{ changed?: number; note?: string }>("/api/captions/add", {
        folder: selectedFolder.value,
        start: prefixText.value,
        end: suffixText.value,
        apply,
      });
      affixPreview.value = res;
      if (apply) {
        toast.success(res.note ?? `Updated ${res.changed ?? 0} captions`);
        onReload();
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Bulk prepend/append failed");
    }
  }

  async function runFindReplace(dryRun: boolean): Promise<void> {
    if (!selectedFolder.value || !findText.value) return;
    try {
      const res = await apiPost<{ changed?: number; note?: string }>("/api/captions/replace", {
        folder: selectedFolder.value,
        find: findText.value,
        replace: replaceText.value,
        dry_run: dryRun,
      });
      dryRunPreview.value = res;
      if (!dryRun) {
        toast.success(res.note ?? `Updated ${res.changed ?? 0} captions`);
        onReload();
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Find/replace failed");
    }
  }

  return {
    triggerWord,
    triggerResult,
    checkingTrigger,
    prefixText,
    suffixText,
    affixPreview,
    findText,
    replaceText,
    dryRunPreview,
    checkTriggerTokens,
    runBulkAffix,
    runFindReplace,
  };
}
