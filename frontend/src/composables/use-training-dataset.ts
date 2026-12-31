import { computed } from "vue";
import { useComposerStore } from "@/stores/composer";
import { useSchemaStore } from "@/stores/schema";

export function useTrainingDataset() {
  const schema = useSchemaStore();
  const composer = useComposerStore();
  const dataset = computed(() => schema.datasets.find((d) => d.path === composer.imageFolder));
  const ready = computed(() => {
    const ds = dataset.value;
    const count = ds?.count ?? ds?.pictures ?? 0;
    return count > 0 && (ds?.captioned ?? 0) >= count;
  });
  return { dataset, ready };
}
