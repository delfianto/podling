<script setup lang="ts">
import { computed, ref } from "vue";
import { ArrowRight, History } from "@lucide/vue";
import { type HistoricalRun } from "@shared/types";
import { BaseButton } from "@/components/common";
import RunLossTrend from "./RunLossTrend.vue";

const props = defineProps<{ runs: HistoricalRun[] }>();
const emit = defineEmits<{ inspect: [run: HistoricalRun]; history: [] }>();
const selected = ref("");
const recent = computed(() => props.runs.slice(0, 3));
const current = computed(
  () => recent.value.find((item) => item.id === selected.value) ?? recent.value[0],
);
function started(run: HistoricalRun) {
  return run.started_at
    ? new Date(run.started_at * 1000).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "";
}
</script>
<template>
  <section class="panel min-w-0">
    <div class="flex items-center justify-between border-b border-hairline px-4 py-3">
      <h2 class="panel-title">Recent runs</h2>
      <BaseButton variant="bare" size="compact" @click="emit('history')"
        ><History class="size-4" />Run history</BaseButton
      >
    </div>
    <div v-if="current" class="p-4 space-y-4">
      <div class="space-y-1">
        <BaseButton
          v-for="item in recent"
          :key="item.id"
          variant="bare"
          :aria-pressed="current.id === item.id"
          class="run-row"
          @click="selected = item.id"
        >
          <span class="min-w-0 flex-1">
            <span class="block font-semibold text-base-content truncate" :title="item.lora">{{
              item.lora
            }}</span>
            <span class="block text-caption font-normal text-muted truncate"
              >{{ item.family_label || item.family }} · {{ started(item) }}</span
            >
          </span>
          <span
            class="text-caption font-medium capitalize"
            :class="item.status === 'stopped' ? 'text-warning' : 'text-subtle'"
            >{{ item.status || "Saved" }}</span
          >
        </BaseButton>
      </div>
      <RunLossTrend :run="current" />
      <BaseButton variant="outline" @click="emit('inspect', current)"
        >Inspect loss and samples <ArrowRight class="size-4"
      /></BaseButton>
    </div>
    <p v-else class="text-xs text-muted p-4">Completed runs will appear here.</p>
  </section>
</template>
<style scoped>
.btn.run-row {
  display: flex;
  width: 100%;
  height: auto;
  text-align: left;
  padding: 8px 12px;
  border-left: 3px solid transparent;
  gap: 12px;
}
.btn.run-row[aria-pressed="true"] {
  border-left-color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 8%, transparent);
}
</style>
