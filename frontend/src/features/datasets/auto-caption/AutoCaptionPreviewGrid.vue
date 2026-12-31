<script setup lang="ts">
import { computed } from "vue";
import { thumbUrl } from "@/shared/api/client";
import { type CaptionEntry } from "@/shared/types";
import { BaseBadge } from "@/shared/ui";
import { countCaptionWords } from "../caption-editor/caption-filter";
import { type CaptionPreviewResult, type CaptionVariant } from "./use-caption-job";

const props = defineProps<{
  preview: CaptionPreviewResult[];
  entries: CaptionEntry[];
  variant: CaptionVariant;
}>();

const entryByName = computed(() => {
  const map = new Map<string, CaptionEntry>();
  for (const item of props.entries) {
    map.set(item.name, item);
  }
  return map;
});
</script>

<template>
  <div
    v-if="preview.length"
    class="grid max-h-72 grid-cols-1 gap-2 overflow-y-auto pt-1 xl:grid-cols-2"
  >
    <div
      v-for="item in preview"
      :key="item.name"
      class="flex gap-2.5 rounded-md border border-hairline bg-base-100/80 p-2"
    >
      <div
        v-if="entryByName.get(item.name)"
        class="size-16 shrink-0 overflow-hidden rounded border border-hairline bg-base-300"
      >
        <img
          :src="thumbUrl(entryByName.get(item.name)!.path, 256)"
          :alt="item.name"
          loading="lazy"
          class="h-full w-full object-cover"
        />
      </div>
      <div class="min-w-0 flex-1 space-y-1">
        <div class="flex items-center justify-between gap-2">
          <span class="truncate font-mono text-[11px] font-medium text-base-content">
            {{ item.name }}
          </span>
          <BaseBadge v-if="!item.error" variant="neutral" mono>
            {{ countCaptionWords(item[variant]) }}w
          </BaseBadge>
          <BaseBadge v-else variant="error" mono>error</BaseBadge>
        </div>
        <p v-if="item.error" class="text-[11px] text-error">{{ item.error }}</p>
        <p v-else class="line-clamp-3 whitespace-pre-wrap text-[11px] leading-relaxed text-subtle">
          {{ item[variant] }}
        </p>
      </div>
    </div>
  </div>
</template>
