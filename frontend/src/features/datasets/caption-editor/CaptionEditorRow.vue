<script setup lang="ts">
import { Save } from "@lucide/vue";
import { thumbUrl } from "@/shared/api/client";
import { type CaptionEntry } from "@/shared/types";
import { BaseBadge, BaseButton } from "@/shared/ui";
import { countCaptionWords } from "./caption-filter";

defineProps<{
  item: CaptionEntry;
  value: string;
  dirty: boolean;
}>();

const emit = defineEmits<{
  change: [payload: { path: string; value: string; original: string }];
  save: [item: CaptionEntry];
}>();
</script>

<template>
  <div
    class="flex gap-3 rounded-lg border bg-base-200/80 p-2.5 transition-colors"
    :class="
      dirty ? 'border-warning/60 bg-warning/5' : 'border-hairline hover:border-hairline-strong'
    "
  >
    <div
      class="relative h-28 w-20 shrink-0 overflow-hidden rounded-md border border-hairline bg-base-300 sm:w-28"
    >
      <img
        :src="thumbUrl(item.path, 256)"
        :alt="item.name"
        decoding="async"
        loading="lazy"
        class="h-full w-full object-cover"
      />
      <span
        v-if="item.width && item.height"
        class="absolute right-1 bottom-1 rounded bg-black/80 px-1 py-0.5 font-mono text-[9px] text-white"
      >
        {{ item.width }}×{{ item.height }}
      </span>
    </div>

    <div class="flex min-w-0 flex-1 flex-col justify-between gap-1.5">
      <div class="flex items-center justify-between gap-2">
        <span
          class="truncate font-mono text-[11px] font-medium text-base-content"
          :title="item.name"
        >
          {{ item.name }}
        </span>
        <div class="flex shrink-0 items-center gap-1.5">
          <BaseBadge :variant="countCaptionWords(value) === 0 ? 'warning' : 'neutral'" mono>
            {{ countCaptionWords(value) }}w
          </BaseBadge>

          <BaseButton
            v-if="dirty"
            size="xs"
            variant="primary"
            title="Save caption (Ctrl+S)"
            @click="emit('save', item)"
          >
            <template #icon-left><Save class="size-3" /></template>
            <span>Save</span>
          </BaseButton>
        </div>
      </div>

      <textarea
        :value="value"
        rows="4"
        placeholder="Enter training caption..."
        class="textarea textarea-bordered min-h-0 w-full flex-1 resize-none border-hairline-strong bg-base-100 p-2 text-xs leading-snug text-base-content focus:border-primary focus:outline-none"
        @input="
          emit('change', {
            path: item.path,
            value: ($event.target as HTMLTextAreaElement).value,
            original: item.caption ?? '',
          })
        "
        @keydown.ctrl.s.prevent="emit('save', item)"
        @keydown.meta.s.prevent="emit('save', item)"
      />
    </div>
  </div>
</template>
