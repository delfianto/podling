<script setup lang="ts">
import { computed } from "vue";
import { type SchemaRow } from "@/shared/types";
import { BaseInput, BaseToggle } from "@/shared/ui";
import { useComposerStore } from "@/stores/composer";
import { formatDecimal } from "@/shared/utils/format";
const composerStore = useComposerStore();
const props = defineProps<{ row: SchemaRow; currentValue: unknown }>();
const emit = defineEmits<{ change: [value: unknown] }>();
function updateValue(value: unknown) {
  emit("change", value);
}
const cadenceLaterPart = computed(() => props.row.parts?.[0] ?? null);
const cadenceUntilPart = computed(() => props.row.parts?.[1] ?? null);
const cadenceAfterPart = computed(() => props.row.parts?.[2] ?? null);

const isCadenceSplitEnabled = computed(() => {
  const part = cadenceLaterPart.value;
  if (!part) return false;
  const v = composerStore.draftValues[part.key] ?? part.default ?? false;
  return v === true || v === "true" || v === 1 || v === "1";
});

function toggleCadenceSplit(enabled: boolean): void {
  const part = cadenceLaterPart.value;
  if (!part) return;
  composerStore.setFieldValue(part.key, enabled);
  if (enabled && props.row.tick_fills) {
    for (const [fillKey, fillVal] of Object.entries(props.row.tick_fills)) {
      if (
        composerStore.draftValues[fillKey] === props.row.default ||
        composerStore.draftValues[fillKey] === undefined
      ) {
        composerStore.setFieldValue(fillKey, fillVal);
      }
    }
  }
}
</script>
<template>
  <div
    class="flex flex-wrap items-center gap-2.5 rounded-lg border border-hairline bg-base-100/60 p-2 text-xs"
  >
    <div class="flex items-center gap-1.5">
      <span class="text-subtle">Every</span>
      <div class="w-18">
        <BaseInput
          :model-value="formatDecimal(currentValue)"
          size="xs"
          mono
          input-class="text-center font-semibold"
          @update:model-value="updateValue($event)"
        />
      </div>
      <span class="text-subtle">epoch(s)</span>
    </div>

    <template v-if="cadenceLaterPart">
      <div class="h-4 w-px bg-hairline hidden sm:block" />
      <BaseToggle
        :model-value="isCadenceSplitEnabled"
        size="compact"
        label="Change rate later"
        @update:model-value="toggleCadenceSplit"
      />
    </template>

    <template v-if="isCadenceSplitEnabled && cadenceUntilPart && cadenceAfterPart">
      <div class="flex flex-wrap items-center gap-1.5">
        <span class="text-subtle">up to epoch</span>
        <div class="w-18">
          <BaseInput
            :model-value="
              formatDecimal(
                composerStore.draftValues[cadenceUntilPart.key] ?? cadenceUntilPart.default,
              )
            "
            size="xs"
            mono
            input-class="text-center font-semibold"
            @update:model-value="composerStore.setFieldValue(cadenceUntilPart.key, $event)"
          />
        </div>
        <span class="text-subtle">then every</span>
        <div class="w-18">
          <BaseInput
            :model-value="
              formatDecimal(
                composerStore.draftValues[cadenceAfterPart.key] ?? cadenceAfterPart.default,
              )
            "
            size="xs"
            mono
            input-class="text-center font-semibold"
            @update:model-value="composerStore.setFieldValue(cadenceAfterPart.key, $event)"
          />
        </div>
        <span class="text-subtle">epoch(s)</span>
      </div>
    </template>
  </div>
</template>
