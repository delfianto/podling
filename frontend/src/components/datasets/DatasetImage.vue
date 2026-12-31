<script setup lang="ts">
import { ref, watch } from "vue";
import { LoaderCircle, ImageOff } from "@lucide/vue";
import { mediaUrl, thumbUrl } from "@/shared/api/client";
import { type CaptionEntry } from "@/shared/types";
import { type Size } from "@/utils/image-viewport";

defineOptions({ inheritAttrs: false });
const props = defineProps<{ item: CaptionEntry }>();
const emit = defineEmits<{ loaded: [size: Size] }>();
const loaded = ref(false);
const failed = ref(false);
const source = ref("");
// Skip intermediate originals while the user holds a navigation key.
watch(
  () => props.item.path,
  (path, previous, cleanup) => {
    loaded.value = false;
    failed.value = false;
    source.value = "";
    if (!previous) source.value = mediaUrl(path);
    else {
      const timer = setTimeout(() => (source.value = mediaUrl(path)), 80);
      cleanup(() => clearTimeout(timer));
    }
  },
  { immediate: true },
);
function onLoad(event: Event) {
  const img = event.target as HTMLImageElement;
  if (img.getAttribute("src") !== source.value) return;
  loaded.value = true;
  emit("loaded", { width: img.naturalWidth, height: img.naturalHeight });
}
function onError(event: Event) {
  if ((event.target as HTMLImageElement).getAttribute("src") !== source.value) return;
  if (source.value === mediaUrl(props.item.path)) source.value = thumbUrl(props.item.path, 384);
  else failed.value = true;
}
</script>
<template>
  <img
    v-if="source && !failed"
    :key="source"
    v-bind="$attrs"
    :src="source"
    :alt="item.name"
    decoding="async"
    draggable="false"
    @load="onLoad"
    @error="onError"
  />
  <span v-if="failed" class="flex items-center gap-2 text-xs" role="alert"
    ><ImageOff class="size-4" />Image unavailable</span
  >
  <LoaderCircle
    v-else-if="!loaded"
    class="absolute size-5 animate-spin"
    aria-label="Loading image"
  />
  <span
    v-else-if="source !== mediaUrl(item.path)"
    class="absolute left-2 top-2 bg-black/75 text-white text-caption rounded px-2 py-1"
    >Original unavailable · thumbnail</span
  >
</template>
