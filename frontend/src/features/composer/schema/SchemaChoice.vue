<script setup lang="ts">
import { computed, ref } from "vue";
import { type SchemaRow } from "@/shared/types";
import { ChevronDown } from "@lucide/vue";
import { PopoverRoot, PopoverTrigger, PopoverContent, PopoverPortal, PopoverAnchor } from "reka-ui";
import { BaseButton, BaseInput, BaseSelect } from "@/shared/ui";
import { formatDecimal } from "@/shared/utils/format";
import { useComposerStore } from "../store/composer";
const composerStore = useComposerStore();
const showComboMenu = ref(false);
const props = defineProps<{ row: SchemaRow; currentValue: unknown; isNumericLike: boolean }>();
const emit = defineEmits<{ change: [value: unknown] }>();
function updateValue(value: unknown) {
  emit("change", value);
}
function resolveMatchingChoice(val: unknown, choices?: string[]): string {
  if (!choices || choices.length === 0) return String(val ?? "");
  const strVal = String(val ?? "").trim();

  if (choices.includes(strVal)) return strVal;

  const lower = strVal.toLowerCase();
  const caseMatch = choices.find((ch) => ch.toLowerCase() === lower);
  if (caseMatch !== undefined) return caseMatch;

  const numVal = Number(strVal);
  if (!Number.isNaN(numVal) && strVal !== "") {
    const numMatch = choices.find((ch) => {
      const chNum = Number(ch);
      return !Number.isNaN(chNum) && chNum === numVal;
    });
    if (numMatch !== undefined) return numMatch;
  }

  return strVal || choices[0] || "";
}

function formatDecimalValue(val: unknown): string {
  return formatDecimal(val, "");
}

const selectedChoice = computed(() => {
  return resolveMatchingChoice(props.currentValue, props.row.choices);
});
</script>
<template>
  <PopoverRoot v-if="row.kind === 'combo'" v-model:open="showComboMenu">
    <PopoverAnchor as-child>
      <BaseInput
        :model-value="isNumericLike ? formatDecimalValue(currentValue) : String(currentValue)"
        :placeholder="
          composerStore.formState.placeholders?.[row.key] || formatDecimalValue(row.default) || ''
        "
        :mono="isNumericLike"
        @update:model-value="updateValue($event)"
      >
        <template #suffix>
          <PopoverTrigger as-child>
            <BaseButton size="icon-xs" variant="bare" title="Pick from common preset values"
              ><ChevronDown class="size-4"
            /></BaseButton>
          </PopoverTrigger>
        </template>
      </BaseInput>
    </PopoverAnchor>
    <PopoverPortal>
      <PopoverContent
        align="start"
        :side-offset="4"
        :collision-padding="8"
        class="panel z-50 w-(--reka-popover-trigger-width) max-h-52 overflow-y-auto p-1 shadow-lg"
      >
        <BaseButton
          v-for="ch in row.choices"
          :key="ch"
          size="compact"
          variant="bare"
          class="w-full"
          :aria-pressed="selectedChoice === ch"
          @click="
            updateValue(ch);
            showComboMenu = false;
          "
        >
          <span
            class="mr-auto truncate"
            :class="{ 'font-mono': isNumericLike, 'text-primary': selectedChoice === ch }"
            >{{ row.labels?.[ch] ?? (isNumericLike ? formatDecimalValue(ch) : ch) }}</span
          >
        </BaseButton>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
  <template
    v-else-if="
      (row.kind === 'choice' || row.kind === 'radio') && row.choices && row.choices.length > 0
    "
  >
    <div
      v-if="row.kind === 'radio' && row.choices.length <= 3"
      class="flex flex-wrap w-full rounded-lg border border-hairline-strong bg-base-100 p-0.5 items-center"
    >
      <BaseButton
        v-for="ch in row.choices"
        :key="ch"
        size="pill"
        :active="selectedChoice === ch"
        class="min-w-fit flex-1"
        :aria-pressed="selectedChoice === ch"
        @click="updateValue(ch)"
      >
        {{ row.labels?.[ch] ?? (isNumericLike ? formatDecimalValue(ch) : ch) }}
      </BaseButton>
    </div>

    <BaseSelect
      v-else
      :model-value="selectedChoice"
      :mono="isNumericLike"
      :options="
        row.choices.map((ch) => ({
          value: ch,
          label: row.labels?.[ch] ?? (isNumericLike ? formatDecimalValue(ch) : ch),
        }))
      "
      @update:model-value="updateValue($event)"
    />
  </template>
</template>
