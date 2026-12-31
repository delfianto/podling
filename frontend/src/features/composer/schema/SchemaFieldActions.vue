<script setup lang="ts">
import { computed } from "vue";
import { type SchemaRow } from "@/shared/types";
import { HelpCircle, RotateCcw, X } from "@lucide/vue";
import { PopoverRoot, PopoverTrigger, PopoverPortal, PopoverContent, PopoverClose } from "reka-ui";
import { BaseButton } from "@/shared/ui";
import { formatDecimal } from "@/shared/utils/format";
import { useComposerStore } from "../store/composer";
const props = defineProps<{ row: SchemaRow; note: string }>();
const composerStore = useComposerStore();
const isModified = computed(() => {
  if (composerStore.modifiedKeys.has(props.row.key)) return true;
  if (props.row.parts) {
    return props.row.parts.some((p) => p.key && composerStore.modifiedKeys.has(p.key));
  }
  return false;
});

function resetRowAndParts(): void {
  composerStore.resetField(props.row.key);
  if (props.row.parts) {
    for (const part of props.row.parts) {
      if (part.key) {
        composerStore.resetField(part.key);
      }
    }
  }
}
</script>
<template>
  <div class="flex shrink-0 items-center gap-1">
    <BaseButton
      v-if="isModified"
      size="xs"
      variant="bare"
      :title="'Reset to preset ' + formatDecimal(composerStore.baselineValues[row.key])"
      @click="resetRowAndParts"
    >
      <RotateCcw class="size-3.5 text-primary" /><span v-if="row.kind !== 'check'">Reset</span>
    </BaseButton>
    <PopoverRoot>
      <PopoverTrigger as-child>
        <BaseButton
          variant="bare"
          size="icon-xs"
          :aria-label="'Details for ' + (row.label || row.key)"
          :title="note || row.hint || 'Parameter details'"
        >
          <HelpCircle class="size-3.5" :class="note ? 'text-warning' : 'text-muted'" />
        </BaseButton>
      </PopoverTrigger>
      <PopoverPortal>
        <PopoverContent
          align="end"
          :side-offset="6"
          :collision-padding="12"
          class="panel z-50 max-h-[70dvh] w-84 max-w-[90vw] overflow-y-auto space-y-2 p-3 text-xs shadow-lg wrap-anywhere"
        >
          <div class="flex items-start justify-between gap-2">
            <strong>{{ row.label || row.key }}</strong>
            <PopoverClose as-child
              ><BaseButton size="icon-xs" variant="bare" title="Close details"
                ><X class="size-4" /></BaseButton
            ></PopoverClose>
          </div>
          <p v-if="note" class="text-warning">{{ note }}</p>
          <p v-if="row.hint" class="whitespace-pre-line text-subtle">{{ row.hint }}</p>
          <p v-if="row.slide_hint" class="whitespace-pre-line text-muted">{{ row.slide_hint }}</p>
          <div class="border-t border-hairline pt-2 text-caption text-muted">
            <span class="font-mono">{{ row.key }}</span>
            <p v-if="row.default != null && typeof row.default !== 'object'">
              Default · {{ formatDecimal(row.default) }}
            </p>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </div>
</template>
