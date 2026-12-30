<script setup lang="ts">
import { computed } from "vue";
import { ArrowDown, ArrowRight, ArrowUp, Pause, Play, Trash2 } from "@lucide/vue";
import { BaseButton } from "@/components/common";
import { useComposerStore } from "@/stores/composer";
import { useRunStore } from "@/stores/run";

const runStore = useRunStore();
const composer = useComposerStore();
const queue = computed(() => runStore.run?.web_queue);
const busyQueue = computed(() => (queue.value?.items.length ?? 0) > 3);
const progress = computed(() => runStore.run?.progress);
</script>

<template>
  <div class="flex min-h-0 flex-col gap-4 overflow-y-auto">
    <section
      class="panel flex flex-col overflow-hidden [&>:not(ol)]:shrink-0"
      :class="busyQueue ? 'min-h-80' : 'shrink-0'"
    >
      <header
        class="flex min-h-14.5 flex-wrap items-center justify-between gap-2 border-b border-hairline px-4 py-3"
      >
        <h2 class="panel-title">
          Training queue <span class="ml-1 font-normal text-muted">{{ queue?.items.length }}</span>
        </h2>
        <BaseButton
          v-if="queue?.held"
          variant="primary"
          size="compact"
          @click="runStore.startQueue()"
        >
          <Play class="size-3.5" /> Start queue
        </BaseButton>
        <BaseButton
          v-else
          variant="outline"
          size="compact"
          :disabled="!queue"
          title="Prevent the next job from starting. The current run continues."
          @click="runStore.holdQueue()"
        >
          <Pause class="size-3.5" /> Hold queue
        </BaseButton>
      </header>
      <p v-if="!queue || runStore.lastError" class="p-4 text-xs text-muted">
        {{ runStore.lastError ? "Queue status unavailable" : "Checking queue…" }}
      </p>
      <template v-if="queue">
        <div class="flex items-baseline gap-2 bg-base-300 px-4 py-2 text-caption">
          <strong class="shrink-0" :class="queue.held ? 'text-warning' : 'text-success'">
            {{ queue.held ? "On hold" : "Auto-start on" }}
          </strong>
          <span class="text-muted wrap-anywhere">{{
            queue.held
              ? queue.reason || "Pending jobs wait until you start the queue."
              : queue.waiting || "Jobs run one at a time."
          }}</span>
        </div>
        <div
          v-if="runStore.isActiveOrStarting && runStore.run"
          class="space-y-2 border-b border-hairline px-4 py-3 text-xs"
        >
          <div class="flex items-center gap-3">
            <span class="font-semibold capitalize text-primary">{{ runStore.run.state }}</span>
            <strong class="truncate" :title="runStore.run.lora">{{ runStore.run.lora }}</strong>
            <span v-if="progress" class="ml-auto font-mono"
              >{{ Math.round(progress.percent) }}%</span
            >
          </div>
          <progress
            v-if="progress"
            class="progress progress-primary h-1.5 w-full"
            :value="progress.percent"
            max="100"
            aria-label="Training progress"
          />
        </div>
        <div v-if="!queue.items.length" class="space-y-1 p-4 text-xs">
          <h3 class="font-semibold">No jobs waiting</h3>
          <p class="text-muted">Add a job from Composer or clone a previous run.</p>
        </div>
        <ol v-else class="min-h-0 divide-y divide-hairline overflow-y-auto">
          <li
            v-for="(item, idx) in queue.items"
            :key="item.id"
            class="flex items-center gap-3 px-3 py-2 hover:bg-surface-hover"
          >
            <span class="w-5 shrink-0 text-center font-mono text-xs text-muted">{{ idx + 1 }}</span>
            <div class="min-w-0 flex-1 text-caption text-muted">
              <div class="truncate text-xs font-semibold text-base-content" :title="item.lora">
                {{ item.lora }}
              </div>
              <p class="truncate" :title="item.image_folder">
                {{ item.family }} · {{ item.image_folder }}
              </p>
              <p v-if="item.summary" class="truncate" :title="item.summary">{{ item.summary }}</p>
            </div>
            <div class="flex items-center">
              <BaseButton
                size="square-compact"
                :disabled="idx === 0"
                title="Move run up in queue"
                :aria-label="'Move ' + item.lora + ' up'"
                @click="runStore.moveQueueItem(item.id, -1)"
              >
                <ArrowUp class="size-4" />
              </BaseButton>
              <BaseButton
                size="square-compact"
                :disabled="idx === queue.items.length - 1"
                title="Move run down in queue"
                :aria-label="'Move ' + item.lora + ' down'"
                @click="runStore.moveQueueItem(item.id, 1)"
              >
                <ArrowDown class="size-4" />
              </BaseButton>
              <BaseButton
                size="square-compact"
                title="Remove from queue"
                :aria-label="'Remove ' + item.lora + ' from queue'"
                class="ml-1 hover:text-error"
                @click="runStore.removeQueueItem(item.id)"
              >
                <Trash2 class="size-4" />
              </BaseButton>
            </div>
          </li>
        </ol>
      </template>
    </section>

    <section class="panel shrink-0">
      <header
        class="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-4 py-3"
      >
        <h2 class="panel-title">Composer draft</h2>
        <BaseButton size="compact" variant="bare" @click="$router.push('/composer')"
          >Open Composer <ArrowRight class="size-4"
        /></BaseButton>
      </header>
      <div v-if="!busyQueue" class="space-y-3 p-4 text-xs">
        <h3
          v-if="composer.draftValues.LORA_NAME"
          class="truncate font-semibold"
          :title="String(composer.draftValues.LORA_NAME)"
        >
          {{ composer.draftValues.LORA_NAME }}
        </h3>
        <dl
          class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 [&>dt]:text-muted [&>dd]:truncate"
        >
          <dt>Dataset</dt>
          <dd :title="composer.imageFolder">
            {{ composer.imageFolder.split("/").filter(Boolean).at(-1) || "Choose a dataset" }}
          </dd>
          <dt>Model</dt>
          <dd>{{ composer.currentFamilyDesc?.display_name || composer.family || "—" }}</dd>
          <template v-if="composer.presetName"
            ><dt>Preset</dt>
            <dd :title="composer.presetName">{{ composer.presetName }}</dd></template
          >
          <dt>Epochs</dt>
          <dd class="font-mono">{{ composer.draftValues.MAX_TRAIN_EPOCHS ?? "—" }}</dd>
          <dt>Device</dt>
          <dd class="font-mono">GPU {{ composer.selectedGpuIndex }}</dd>
        </dl>
      </div>
      <p v-else class="truncate px-4 py-3 text-xs text-muted">
        {{ composer.draftValues.LORA_NAME || composer.family }} ·
        {{ composer.draftValues.MAX_TRAIN_EPOCHS ?? "—" }} epochs · GPU
        {{ composer.selectedGpuIndex }}
      </p>
    </section>
  </div>
</template>
