<script setup lang="ts">
import { computed } from "vue";
import { PopoverRoot, PopoverTrigger, PopoverContent, PopoverPortal } from "reka-ui";
import { ChevronDown, Cpu } from "@lucide/vue";
import { BaseButton } from "@/shared/ui";
import { formatBytes } from "@/shared/utils/format";
import { cleanGpuName, gpuVramPercent, resolveAvailableGpus } from "@/shared/utils/hardware";
import { useRunStore } from "@/features/cockpit";
const run = useRunStore();
const gpus = computed(() => resolveAvailableGpus(run.stats));
</script>
<template>
  <PopoverRoot>
    <PopoverTrigger as-child>
      <BaseButton variant="bare" size="compact" title="Hardware usage">
        <Cpu class="size-4" />
        <span class="hidden xl:inline max-w-40 truncate" v-if="run.isRunning">{{
          run.run?.lora
        }}</span>
        <span v-if="run.isActiveOrStarting" class="text-success">Training</span>
        <span v-else-if="gpus.length">{{ gpus.length }} GPU{{ gpus.length === 1 ? "" : "s" }}</span>
        <span v-else>Hardware</span>
        <span
          v-for="gpu in gpus.slice(0, 2)"
          :key="gpu.index"
          class="hidden lg:flex items-center gap-1.5 text-caption font-mono-num text-muted"
        >
          <span class="h-1.5 w-16 shrink-0 bg-hairline-strong rounded-xs overflow-hidden">
            <span
              class="block h-full"
              :class="gpu.util > 92 ? 'bg-warning' : 'bg-primary'"
              :style="{ width: gpu.util + '%' }"
            />
          </span>
          <span class="w-[4ch] shrink-0 text-right">{{ gpu.util }}%</span>
        </span>
        <ChevronDown class="size-3.5" />
      </BaseButton>
    </PopoverTrigger>
    <PopoverPortal>
      <PopoverContent
        align="end"
        :side-offset="10"
        class="panel w-84 p-4 z-50 space-y-3 text-xs"
        aria-label="Hardware usage"
      >
        <h2 class="panel-title">Hardware usage</h2>
        <div v-for="gpu in gpus" :key="gpu.index" class="space-y-1.5">
          <div class="flex justify-between font-semibold">
            <span>{{ cleanGpuName(gpu.name) }}</span><span>{{ gpu.util }}% load</span>
          </div>
          <div class="h-1.5 bg-hairline rounded-sm overflow-hidden">
            <div
              class="h-full bg-primary"
              :style="{ width: gpuVramPercent(gpu.vramUsedBytes, gpu.vramTotalBytes) + '%' }"
            />
          </div>
          <div class="flex justify-between font-mono text-caption text-muted">
            <span
              >{{ formatBytes(gpu.vramUsedBytes) }} / {{ formatBytes(gpu.vramTotalBytes) }}</span
            >
            <span v-if="gpu.temp">{{ gpu.temp }}°C</span
            ><span v-if="gpu.power">{{ gpu.power }} W</span>
          </div>
        </div>
        <dl
          v-if="run.stats"
          class="grid grid-cols-[1fr_auto] gap-y-2 pt-3 border-t border-hairline text-subtle [&>dd]:font-mono [&>dd]:text-right"
        >
          <template v-if="run.stats.cpu_util != null"
            ><dt>CPU</dt>
            <dd>
              {{ run.stats.cpu_util }}%
              <span v-if="run.stats.cpu_temp">· {{ run.stats.cpu_temp }}°C</span>
            </dd></template
          >
          <dt>Memory</dt>
          <dd>{{ formatBytes(run.stats.ram[0]) }} / {{ formatBytes(run.stats.ram[1]) }}</dd>
          <template v-if="run.stats.disk"
            ><dt>Disk free</dt>
            <dd>{{ formatBytes(run.stats.disk.free) }}</dd></template
          >
        </dl>
        <p v-else class="text-muted">Waiting for hardware data…</p>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
