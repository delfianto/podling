<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from "reka-ui";
import { Check, ChevronDown, Folder, RefreshCw, Search } from "@lucide/vue";
import { type DatasetSummary } from "@/shared/types";
import { BaseButton, BaseInput } from "@/shared/ui";

const props = defineProps<{
  modelValue: string;
  datasets: DatasetSummary[];
}>();

const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "refresh"): void;
}>();

const open = ref(false);
const query = ref("");
const activeIndex = ref(0);
const searchRef = ref<InstanceType<typeof BaseInput> | null>(null);

const selected = computed(() => props.datasets.find((ds) => ds.path === props.modelValue));

const filtered = computed(() => {
  const term = query.value.trim().toLowerCase();
  if (!term) return props.datasets;
  return props.datasets.filter(
    (ds) => ds.name.toLowerCase().includes(term) || ds.path.toLowerCase().includes(term),
  );
});

function selectDataset(path: string) {
  emit("update:modelValue", path);
  open.value = false;
  query.value = "";
}

async function handleOpenChange(next: boolean) {
  open.value = next;
  if (next) {
    query.value = "";
    const idx = props.datasets.findIndex((ds) => ds.path === props.modelValue);
    activeIndex.value = idx >= 0 ? idx : 0;
    await nextTick();
    const el = searchRef.value?.$el as HTMLElement | undefined;
    el?.querySelector("input")?.focus();
  }
}

function handleKeydown(event: KeyboardEvent) {
  const list = filtered.value;
  if (!list.length) return;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    activeIndex.value = (activeIndex.value + 1) % list.length;
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    activeIndex.value = (activeIndex.value - 1 + list.length) % list.length;
  } else if (event.key === "Enter") {
    event.preventDefault();
    const pick = list[Math.min(activeIndex.value, list.length - 1)];
    if (pick) selectDataset(pick.path);
  }
}
</script>

<template>
  <PopoverRoot :open="open" @update:open="handleOpenChange">
    <PopoverTrigger as-child>
      <BaseButton
        variant="outline"
        size="compact"
        class="max-w-xs min-w-0 justify-between gap-2 border-hairline-strong bg-base-100 px-2.5 text-xs font-semibold text-base-content hover:bg-surface-hover"
        aria-label="Dataset folder"
        :title="selected?.path || 'Select dataset'"
      >
        <span class="flex min-w-0 items-center gap-1.5">
          <Folder class="size-3.5 shrink-0 text-muted" />
          <span class="truncate">
            {{ selected ? selected.name : datasets.length ? "Select dataset" : "No datasets" }}
          </span>
        </span>
        <ChevronDown class="size-3.5 shrink-0 text-muted" />
      </BaseButton>
    </PopoverTrigger>

    <PopoverPortal>
      <PopoverContent
        align="start"
        :side-offset="6"
        class="panel z-50 w-80 overflow-hidden p-2 text-xs shadow-lg"
        aria-label="Dataset picker"
        @keydown="handleKeydown"
      >
        <div class="mb-2 flex items-center gap-1.5">
          <div v-if="datasets.length > 5" class="min-w-0 flex-1">
            <BaseInput
              ref="searchRef"
              v-model="query"
              size="compact"
              placeholder="Filter datasets…"
              aria-label="Filter datasets"
              @update:model-value="activeIndex = 0"
            >
              <template #prefix>
                <Search class="size-3.5" />
              </template>
            </BaseInput>
          </div>
          <span v-else class="flex-1 px-1 text-caption font-medium text-muted">Datasets</span>
          <BaseButton
            variant="bare"
            size="square-compact"
            title="Refresh datasets"
            aria-label="Refresh datasets"
            @click="emit('refresh')"
          >
            <RefreshCw class="size-3.5" />
          </BaseButton>
        </div>

        <div v-if="filtered.length === 0" class="px-2 py-4 text-center text-muted">
          No matching datasets.
        </div>

        <ul v-else class="max-h-72 space-y-0.5 overflow-y-auto" role="listbox">
          <li
            v-for="(ds, idx) in filtered"
            :key="ds.path"
            role="option"
            :aria-selected="ds.path === modelValue"
          >
            <button
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-2 text-left transition-colors"
              :class="
                ds.path === modelValue
                  ? 'bg-primary/12 text-primary'
                  : idx === activeIndex
                    ? 'bg-surface-hover text-base-content'
                    : 'text-base-content hover:bg-surface-hover'
              "
              :title="ds.path"
              @click="selectDataset(ds.path)"
              @mouseenter="activeIndex = idx"
            >
              <div class="min-w-0 flex-1">
                <div class="truncate font-medium">{{ ds.name }}</div>
                <div class="font-mono-num text-caption text-muted">
                  {{ ds.captioned ?? 0 }}/{{ ds.count }} captioned
                </div>
              </div>
              <Check v-if="ds.path === modelValue" class="size-3.5 shrink-0 text-primary" />
            </button>
          </li>
        </ul>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
