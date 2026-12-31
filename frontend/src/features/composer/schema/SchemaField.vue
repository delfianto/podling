<script setup lang="ts">
import { computed } from "vue";
import { type SchemaRow } from "@/shared/types";
import { Info } from "@lucide/vue";
import { BaseInput, BaseToggle } from "@/shared/ui";
import SchemaFieldActions from "./SchemaFieldActions.vue";
import SchemaCadence from "./SchemaCadence.vue";
import SchemaBlocks from "./SchemaBlocks.vue";
import SchemaChoice from "./SchemaChoice.vue";
import SchemaSplitControl from "./SchemaSplitControl.vue";
import { isCheckboxValueChecked, isNumericFieldRow, shortenToggleLabel } from "./schema-field-meta";
import { formatDecimal } from "@/shared/utils/format";
import { useComposerStore } from "../store/composer";
import { useSystemStore } from "@/features/system";

const props = defineProps<{
  row: SchemaRow;
  compact?: boolean;
}>();

const composerStore = useComposerStore();
const systemStore = useSystemStore();

const currentValue = computed(() => {
  const val = composerStore.draftValues[props.row.key];
  return val !== undefined ? val : (props.row.default ?? "");
});

const isDisabled = computed(() => composerStore.formState.disabled?.includes(props.row.key));

const dynamicNote = computed(() => composerStore.formState.notes?.[props.row.key] ?? "");

const isCheckboxChecked = computed(() => isCheckboxValueChecked(currentValue.value));

const isNumericLike = computed(() => isNumericFieldRow(props.row));

function updateValue(val: unknown): void {
  composerStore.setFieldValue(props.row.key, val);
}

const displayToggleLabel = computed(() => shortenToggleLabel(props.row));
</script>

<template>
  <!-- Advisory Section Note / Callout -->
  <div v-if="row.kind === 'note'" class="flex items-start gap-2.5 text-xs text-base-content">
    <Info class="h-4 w-4 text-info shrink-0 mt-0.5" />
    <div class="space-y-0.5 min-w-0">
      <div v-if="row.label" class="font-medium text-base-content leading-relaxed">
        {{ row.label }}
      </div>
      <div v-if="row.hint" class="text-[11px] text-muted leading-relaxed">
        {{ row.hint }}
      </div>
    </div>
  </div>

  <!-- Toggle Switch -->
  <div
    v-else-if="row.kind === 'check'"
    class="relative flex items-center justify-between gap-2.5 w-full select-none"
    :class="{ 'opacity-50 pointer-events-none': isDisabled }"
  >
    <div class="flex items-center gap-2.5 min-w-0 flex-1">
      <BaseToggle
        :model-value="isCheckboxChecked"
        :disabled="isDisabled"
        :size="compact ? 'compact' : 'default'"
        @update:model-value="updateValue($event)"
      />
      <span
        class="text-xs font-semibold text-base-content leading-snug truncate cursor-pointer select-none"
        :title="row.label"
        @click="!isDisabled && updateValue(!isCheckboxChecked)"
      >
        {{ displayToggleLabel }}
      </span>
    </div>

    <SchemaFieldActions :row="row" :note="dynamicNote" />
  </div>
  <!-- Standard Label + Input / Select / Editable Combo / Cadence / Split / Blocks / Shown Control -->
  <div
    v-else
    class="relative flex flex-col justify-between h-full gap-1.5"
    :class="{ 'opacity-50 pointer-events-none': isDisabled }"
  >
    <div class="flex items-center justify-between gap-1.5">
      <label class="flex items-center gap-1.5 text-xs font-semibold text-subtle truncate">
        <span class="truncate">{{ row.label || row.key }}</span>
        <span v-if="row.suffix" class="font-mono text-[10px] text-muted shrink-0">
          ({{ row.suffix }})
        </span>
      </label>

      <SchemaFieldActions :row="row" :note="dynamicNote" />
    </div>
    <SchemaChoice
      v-if="['combo', 'choice', 'radio'].includes(row.kind ?? '') && row.choices?.length"
      :row="row"
      :current-value="currentValue"
      :is-numeric-like="isNumericLike"
      @change="updateValue"
    />
    <SchemaCadence
      v-else-if="row.kind === 'cadence'"
      :row="row"
      :current-value="currentValue"
      @change="updateValue"
    />
    <SchemaBlocks
      v-else-if="row.kind === 'blocks'"
      :row="row"
      :current-value="currentValue"
      @change="updateValue"
    />
    <SchemaSplitControl
      v-else-if="row.kind === 'split'"
      :row="row"
      :current-value="currentValue"
      @change="updateValue"
    />

    <!-- 6. Read-Only Shown Status /Synced Folder Row -->
    <template v-else-if="row.kind === 'shown'">
      <div
        class="flex h-8.5 items-center justify-between rounded-lg border border-hairline bg-base-100/60 px-3 font-mono text-xs text-subtle"
      >
        <span class="truncate">
          {{
            row.sets_training_folder
              ? composerStore.imageFolder || "Select dataset folder in Essential Studio"
              : String(currentValue || dynamicNote || "—")
          }}
        </span>
        <span class="badge badge-xs badge-neutral shrink-0">Synced</span>
      </div>
    </template>

    <!-- 7. Multi-line Textarea -->
    <template v-else-if="row.kind === 'text'">
      <textarea
        :value="String(currentValue)"
        :rows="row.lines || 3"
        class="textarea textarea-bordered w-full rounded-lg border-hairline-strong bg-base-100 font-mono text-xs leading-relaxed text-base-content focus:border-primary focus:outline-none"
        @input="updateValue(($event.target as HTMLTextAreaElement).value)"
      />
    </template>

    <!-- 8. Standard Entry / Folder / Path -->
    <template v-else>
      <BaseInput
        :model-value="isNumericLike ? formatDecimal(currentValue) : String(currentValue)"
        :placeholder="
          composerStore.formState.placeholders?.[row.key] || formatDecimal(row.default) || ''
        "
        :mono="isNumericLike || row.kind === 'folder' || row.kind === 'path'"
        @update:model-value="updateValue($event)"
      />
    </template>

    <!-- Inline Hint only when Explain Mode is globally activated -->
    <p
      v-if="systemStore.explainMode && row.hint"
      class="text-[11px] leading-relaxed text-muted pt-0.5"
    >
      {{ row.hint }}
    </p>
  </div>
</template>
