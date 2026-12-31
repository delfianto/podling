<script setup lang="ts">
import { computed } from "vue";
import { type SchemaRow } from "@shared/types";
import { BaseButton } from "@/components/common";
const props = defineProps<{ row: SchemaRow; currentValue: unknown }>();
const emit = defineEmits<{ change: [value: unknown] }>();
function updateValue(value: unknown) {
  emit("change", value);
}
const blocksDict = computed<Record<string, boolean>>(() => {
  const raw = props.currentValue;
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    return raw as Record<string, boolean>;
  }
  return {};
});

const allBlockIds = computed<string[]>(() => {
  const ids: string[] = [];
  for (const grp of props.row.groups ?? []) {
    for (const b of grp.blocks) {
      ids.push(b.id);
    }
  }
  return ids;
});

function isBlockActive(id: string): boolean {
  return Boolean(blocksDict.value[id]);
}

function toggleBlockId(id: string): void {
  const next = { ...blocksDict.value, [id]: !blocksDict.value[id] };
  updateValue(next);
}

function setAllBlocks(on: boolean): void {
  if (!on) {
    updateValue({});
    return;
  }
  const next: Record<string, boolean> = {};
  for (const id of allBlockIds.value) {
    next[id] = true;
  }
  updateValue(next);
}

function applyBlockArea(blockIds: string[]): void {
  const next: Record<string, boolean> = {};
  for (const id of blockIds) {
    next[id] = true;
  }
  updateValue(next);
}

const activeBlocksCount = computed(() => {
  return allBlockIds.value.filter((id) => Boolean(blocksDict.value[id])).length;
});
</script>
<template>
  <div class="rounded-lg border border-hairline bg-base-100/70 p-3 space-y-2.5">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-1.5">
        <BaseButton size="xs" variant="ghost" @click="setAllBlocks(true)">All</BaseButton>
        <BaseButton size="xs" variant="ghost" @click="setAllBlocks(false)">None</BaseButton>
        <template v-if="row.areas">
          <div class="h-3.5 w-px bg-hairline mx-0.5" />
          <BaseButton
            v-for="(areaBlocks, areaName) in row.areas"
            :key="areaName"
            size="xs"
            variant="outline"
            @click="applyBlockArea(areaBlocks)"
          >
            {{ areaName }}
          </BaseButton>
        </template>
      </div>
      <span class="badge badge-xs badge-neutral font-mono">
        {{ activeBlocksCount }} / {{ allBlockIds.length }} blocks selected
      </span>
    </div>

    <div v-if="row.groups && row.groups.length > 0" class="space-y-2">
      <div v-for="grp in row.groups" :key="grp.label" class="space-y-1">
        <div class="text-[10px] font-bold uppercase tracking-wider text-muted">
          {{ grp.label }} Blocks
        </div>
        <div class="flex flex-wrap gap-1">
          <BaseButton
            size="xs"
            variant="bare"
            :aria-pressed="isBlockActive(blk.id)"
            v-for="blk in grp.blocks"
            :key="blk.id"
            type="button"
            class="h-6 min-w-7 rounded border px-1.5 font-mono text-[11px] font-semibold transition cursor-pointer"
            :class="
              isBlockActive(blk.id)
                ? 'border-primary bg-primary/20 text-primary'
                : 'border-hairline bg-base-200/70 text-muted hover:text-base-content'
            "
            @click="toggleBlockId(blk.id)"
          >
            {{ blk.label }}
          </BaseButton>
        </div>
      </div>
    </div>
  </div>
</template>
