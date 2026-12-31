import { computed } from "vue";
import { useComposerStore } from "@/stores/composer";

export function useRecipe() {
  const composerStore = useComposerStore();
  const currentPresetNote = computed(() => {
    const fam = composerStore.currentFamilyDesc;
    if (!fam?.preset_notes) return null;
    return fam.preset_notes[composerStore.presetName] ?? null;
  });

  const parsedRecipe = computed(() => {
    const raw = composerStore.presetName || "Custom Recipe";
    const match = raw.match(/^(.*?)(?:\s*\((.*?)\)\s*)?$/);
    if (match && match[2]) {
      return {
        title: match[1]?.trim() || raw,
        subtitle: match[2]?.trim() || "",
      };
    }
    return {
      title: raw,
      subtitle: "",
    };
  });

  return { parsedRecipe, currentPresetNote };
}
