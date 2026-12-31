import { computed, ref, watch } from "vue";
import { type SchemaRow, type SchemaSection } from "@/shared/types";
import { useComposerStore } from "../store/composer";
import { SUPPRESSED_KEYS } from "../store/schema";
export function useExpertSections() {
  const composerStore = useComposerStore();

  const paramFilter = ref("");

  const hiddenKeySet = computed(() => new Set(composerStore.formState.hidden ?? []));

  function isRowVisible(row: SchemaRow | null): row is SchemaRow {
    if (!row || !row.key) return false;
    if (SUPPRESSED_KEYS.has(row.key)) return false;
    if (hiddenKeySet.value.has(row.key)) return false;
    return true;
  }

  interface VisibleSection {
    section: SchemaSection;
    rows: SchemaRow[];
  }

  const visibleSections = computed<VisibleSection[]>(() => {
    const raw = composerStore.currentFamilyDesc?.form.sections ?? [];
    const kind = composerStore.formState.kind || "standard";
    const out: VisibleSection[] = [];
    for (const sec of raw) {
      if (sec.id && hiddenKeySet.value.has(sec.id)) continue;
      if (sec.id === "slider" && kind !== "slider") continue;
      if (sec.id === "finetune" && kind !== "finetune") continue;
      if (sec.id === "edit" && kind !== "edit") continue;
      const rows = sec.rows.filter(isRowVisible);
      // Keep sections that have at least one non-note parameter row
      const hasInteractiveRow = rows.some((r) => r.kind !== "note");
      if (rows.length > 0 && hasInteractiveRow) {
        out.push({ section: sec, rows });
      }
    }
    return out;
  });

  const selected = computed(() => {
    const index = composerStore.selectedSectionIndex;
    return index == null || paramFilter.value.trim() ? undefined : visibleSections.value[index];
  });

  function selectSection(index: number | null) {
    paramFilter.value = "";
    composerStore.selectedSectionIndex = index;
  }
  watch(
    () => visibleSections.value.length,
    (len) => {
      if (composerStore.selectedSectionIndex != null && composerStore.selectedSectionIndex >= len)
        composerStore.selectedSectionIndex = null;
    },
  );

  function modifiedCountInSection(rows: SchemaRow[]): number {
    let count = 0;
    for (const r of rows) {
      if (composerStore.modifiedKeys.has(r.key)) {
        count++;
      } else if (r.parts?.some((p) => p.key && composerStore.modifiedKeys.has(p.key))) {
        count++;
      }
    }
    return count;
  }

  const groups = computed(() => {
    const q = paramFilter.value.trim().toLowerCase();
    if (!q) return selected.value ? [selected.value] : visibleSections.value;
    return visibleSections.value
      .map(({ section, rows }) => ({
        section,
        rows: rows.filter((row) =>
          [row.key, row.label, row.hint].some((value) => value?.toLowerCase().includes(q)),
        ),
      }))
      .filter((group) => group.rows.length);
  });
  const count = computed(() => groups.value.reduce((sum, g) => sum + g.rows.length, 0));
  return {
    visibleSections,
    groups,
    selected,
    selectSection,
    modifiedCountInSection,
    paramFilter,
    count,
  };
}
