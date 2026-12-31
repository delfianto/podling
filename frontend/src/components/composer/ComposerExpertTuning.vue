<script setup lang="ts">
import { ref, watch } from "vue";
import { Search } from "@lucide/vue";
import { BaseInput, BaseButton } from "@/components/common";
import SchemaField from "@/components/schema/SchemaField.vue";
import { useExpertSections } from "@/composables/use-expert-sections";
import { type SchemaRow } from "@shared/types";
import { useComposerStore } from "@/stores/composer";

const composer = useComposerStore();
const {
  visibleSections,
  groups,
  selected,
  selectSection,
  modifiedCountInSection,
  paramFilter,
  count,
} = useExpertSections();
const scrollArea = ref<HTMLElement>();
watch([paramFilter, () => composer.selectedSectionIndex], () => {
  if (scrollArea.value) scrollArea.value.scrollTop = 0;
});
function spansRow(row: SchemaRow) {
  return (
    ["note", "text", "blocks", "cadence", "split"].includes(row.kind ?? "") ||
    (row.kind === "radio" && (row.choices?.length ?? 0) > 2)
  );
}
</script>

<template>
  <div
    class="grid min-h-0 flex-1 grid-cols-1 grid-rows-[auto_minmax(0,1fr)] gap-4 md:grid-rows-1 md:grid-cols-[clamp(210px,16vw,280px)_minmax(0,1fr)]"
  >
    <aside class="panel flex gap-1 overflow-auto p-2 md:flex-col" aria-label="Expert sections">
      <BaseButton
        variant="bare"
        class="section-link"
        :aria-pressed="!selected && !paramFilter"
        @click="selectSection(null)"
      >
        All parameters
      </BaseButton>
      <BaseButton
        v-for="(group, index) in visibleSections"
        :key="group.section.id || index"
        variant="bare"
        class="section-link"
        :aria-pressed="selected === group"
        @click="selectSection(index)"
      >
        <span class="truncate">{{ group.section.title || "Section " + (index + 1) }}</span>
        <span v-if="modifiedCountInSection(group.rows)" class="text-caption text-primary">{{
          modifiedCountInSection(group.rows)
        }}</span>
      </BaseButton>
    </aside>
    <section class="panel flex min-w-0 flex-col overflow-hidden">
      <header
        class="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-4 py-3"
      >
        <h2 class="panel-title">
          {{ paramFilter ? "Search results" : selected?.section.title || "All parameters" }}
          <span class="ml-1 font-normal text-muted">{{ count }}</span>
        </h2>
        <label class="w-80 max-w-full">
          <span class="sr-only">Filter parameters</span>
          <BaseInput
            v-model="paramFilter"
            type="search"
            size="compact"
            placeholder="Filter parameters…"
          >
            <template #prefix><Search class="size-4" /></template>
          </BaseInput>
        </label>
      </header>
      <div ref="scrollArea" class="min-h-0 flex flex-wrap content-start gap-4 overflow-y-auto p-4">
        <p v-if="!count" class="text-xs text-muted">
          {{ paramFilter ? "No parameters match this filter." : "No parameters available." }}
        </p>
        <section
          v-for="{ section, rows } in groups"
          :key="section.id || section.title"
          class="min-w-0 grow"
          :class="
            rows.length > 2 || rows.some(spansRow)
              ? 'basis-full'
              : rows.length === 2
                ? 'basis-144'
                : 'basis-72'
          "
        >
          <h3 v-if="!selected" class="mb-2 text-xs font-semibold text-subtle">
            {{ section.title }}
          </h3>
          <div class="parameter-grid">
            <div
              v-for="row in rows"
              :key="row.key"
              class="min-w-0 rounded-md border p-2.5"
              :class="[
                spansRow(row) && 'col-span-full',
                row.kind === 'note'
                  ? 'border-info/30 bg-info/10'
                  : 'border-hairline bg-base-300/40',
                row.kind === 'check' && 'flex items-center min-h-12',
              ]"
            >
              <SchemaField :row="row" :compact="row.kind === 'check'" />
            </div>
          </div>
        </section>
      </div>
    </section>
  </div>
</template>

<style scoped>
.btn.section-link {
  flex-shrink: 0;
  justify-content: space-between;
  text-align: left;
}
.btn.section-link[aria-pressed="true"] {
  background: color-mix(in srgb, var(--color-primary) 10%, transparent);
  color: var(--color-primary);
}
.parameter-grid {
  display: grid;
  gap: calc(var(--spacing) * 3);
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
}
</style>
