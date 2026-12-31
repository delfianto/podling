<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Download, FileCode2, Terminal } from "@lucide/vue";
import { type CheckpointItem, type HistoricalRun } from "@/shared/types";
import { downloadUrl } from "@/shared/api/client";
import { formatBytes } from "@/shared/utils/format";
import { BasePillGroup } from "@/shared/ui";
import { useRunStore } from "../store/run";

const props = defineProps<{
  checkpoints: CheckpointItem[];
  outputDir: string;
  consoleLog: string;
  inspectingHistoricalRun: HistoricalRun | null;
  activeLora?: string | null;
  specValues?: Record<string, unknown> | null;
}>();

const runStore = useRunStore();
const bottomTab = ref<"checkpoints" | "console" | "spec">("checkpoints");
const logContainerRef = ref<HTMLDivElement | null>(null);
const isNearBottom = ref(true);
let scrollRaf: number | null = null;

const currentSpec = computed(() => {
  if (props.specValues !== undefined) return props.specValues;
  return props.inspectingHistoricalRun?.values ?? runStore.run?.values ?? null;
});

function handleLogScroll(): void {
  const el = logContainerRef.value;
  if (!el) return;
  isNearBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 64;
}

function cancelScheduledScroll(): void {
  if (scrollRaf !== null && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(scrollRaf);
    scrollRaf = null;
  }
}

function scrollToBottom(): void {
  const el = logContainerRef.value;
  if (!el) return;
  el.scrollTop = el.scrollHeight;
}

function scheduleScrollToBottom(): void {
  if (scrollRaf !== null) return;
  if (typeof requestAnimationFrame !== "function") {
    void nextTick(scrollToBottom);
    return;
  }
  scrollRaf = requestAnimationFrame(() => {
    scrollRaf = null;
    scrollToBottom();
  });
}

watch(
  () => props.consoleLog,
  () => {
    if (bottomTab.value === "console" && isNearBottom.value) {
      scheduleScrollToBottom();
    }
  },
);

watch(bottomTab, (tab) => {
  if (tab === "console") {
    isNearBottom.value = true;
    void nextTick(scheduleScrollToBottom);
  } else {
    cancelScheduledScroll();
  }
});

onBeforeUnmount(cancelScheduledScroll);
</script>

<template>
  <div
    class="flex flex-1 flex-col overflow-hidden rounded-lg border border-hairline bg-base-300 min-h-55"
  >
    <div
      class="flex items-center justify-between border-b border-hairline bg-base-200 px-3 py-1.5 text-xs"
    >
      <BasePillGroup
        :model-value="bottomTab"
        :options="[
          { value: 'checkpoints', label: 'Checkpoints', icon: Download },
          { value: 'console', label: 'Console Log', icon: Terminal },
          { value: 'spec', label: 'Launch Spec', icon: FileCode2 },
        ]"
        @update:model-value="
          (val) => {
            bottomTab = val as 'checkpoints' | 'console' | 'spec';
            if (val === 'console') runStore.pollLog();
          }
        "
      />

      <span class="font-mono text-caption text-muted truncate max-w-sm">
        {{ outputDir || "—" }}
      </span>
    </div>

    <!-- Tab 1: Checkpoints List -->
    <div
      v-if="bottomTab === 'checkpoints'"
      class="flex-1 divide-y divide-hairline overflow-y-auto text-xs"
    >
      <div v-if="checkpoints.length === 0" class="p-6 text-center text-muted">
        {{
          outputDir && outputDir !== "—"
            ? "No checkpoints saved for this run yet."
            : "No active run checkpoints. Hardware in standby."
        }}
      </div>
      <div
        v-for="ckpt in checkpoints"
        :key="ckpt.path"
        class="flex items-center justify-between px-3.5 py-2.5 hover:bg-surface-hover"
      >
        <div class="flex min-w-0 items-center gap-3 overflow-hidden">
          <span
            class="truncate font-mono text-xs font-semibold text-base-content"
            :title="ckpt.name"
          >
            {{ ckpt.name }}
          </span>
          <span
            v-if="ckpt.epoch"
            class="rounded bg-base-200 px-2 py-0.5 font-mono text-xs text-subtle"
          >
            Epoch {{ ckpt.epoch }}
          </span>
        </div>

        <div class="flex shrink-0 items-center gap-3">
          <span class="hidden sm:inline font-mono-num text-xs text-muted">
            {{ formatBytes(ckpt.size) }}
          </span>
          <a
            :href="downloadUrl(ckpt.path)"
            class="btn btn-sm h-7.5 rounded-md btn-ghost border border-hairline bg-base-200 hover:border-primary text-xs font-semibold px-2.5 gap-1.5"
          >
            <Download class="h-3.5 w-3.5 text-primary" />
            <span>Download</span>
          </a>
        </div>
      </div>
    </div>

    <!-- Tab 2: Raw Console Stdout -->
    <div
      v-else-if="bottomTab === 'console'"
      ref="logContainerRef"
      class="flex-1 overflow-y-auto bg-base-100 p-3 font-mono text-caption leading-relaxed text-subtle"
      @scroll.passive="handleLogScroll"
    >
      <pre class="whitespace-pre-wrap">{{ consoleLog || "No console output captured." }}</pre>
    </div>

    <!-- Tab 3: Launch Spec (Read-Only) -->
    <div v-else class="flex-1 overflow-y-auto bg-base-100 p-3 font-mono text-caption text-subtle">
      <div class="mb-2 flex items-center justify-between">
        <span class="font-sans text-xs font-medium text-base-content">
          <template v-if="inspectingHistoricalRun?.lora || activeLora">
            Frozen Launch Values ({{ inspectingHistoricalRun?.lora || activeLora }})
          </template>
          <template v-else> Launch Configuration </template>
        </span>
      </div>
      <pre v-if="currentSpec && Object.keys(currentSpec).length > 0" class="whitespace-pre-wrap">{{
        JSON.stringify(currentSpec, null, 2)
      }}</pre>
      <div v-else class="p-6 text-center text-muted">
        No active run configuration. Hardware in standby.
      </div>
    </div>
  </div>
</template>
