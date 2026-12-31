<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Activity, Copy, Search, Trash2 } from "@lucide/vue";
import { toast } from "vue-sonner";
import { apiPost } from "@/shared/api/client";
import { type HistoricalRun } from "@/shared/types";
import { BaseButton, BaseInput, BaseModal, BaseToggle } from "@/shared/ui";
import { formatDecimal, formatLearnRate, formatLoss } from "@/shared/utils/format";
import { useRunStore } from "../store/run";
import { runDuration, runMetrics } from "./run-history";
import RunLossTrend from "../monitor/RunLossTrend.vue";

const props = defineProps<{ historicalRuns: HistoricalRun[] }>();
const emit = defineEmits<{ inspect: [item: HistoricalRun]; clone: [item: HistoricalRun] }>();
const runStore = useRunStore();

const historySearch = ref("");
const selectedId = ref("");
const confirmDelete = ref(false);
const deleteFiles = ref(false);
const deleting = ref(false);
const deletePreview = ref<{
  checkpoints?: number;
  states?: number;
  previews?: number;
  bytes?: number;
} | null>(null);

const hasDuplicateLoraName = computed(() => {
  const cur = selected.value?.run;
  if (!cur) return false;
  const target = cur.lora.toLowerCase();
  return props.historicalRuns.filter((r) => r.lora.toLowerCase() === target).length > 1;
});

watch(selectedId, () => {
  confirmDelete.value = false;
  deleteFiles.value = false;
  deletePreview.value = null;
});

async function openDeleteConfirm(run: HistoricalRun): Promise<void> {
  confirmDelete.value = true;
  deleteFiles.value = false;
  deletePreview.value = null;
  if (hasDuplicateLoraName.value) return;
  try {
    deletePreview.value = await apiPost<{
      checkpoints?: number;
      states?: number;
      previews?: number;
      bytes?: number;
    }>("/api/runs/delete", { id: run.id, confirm: false });
  } catch {
    deletePreview.value = null;
  }
}

async function deleteSelectedRun(run: HistoricalRun): Promise<void> {
  if (deleting.value) return;
  const removeFiles = deleteFiles.value && !hasDuplicateLoraName.value;
  deleting.value = true;
  try {
    await apiPost(
      "/api/runs/delete",
      removeFiles ? { id: run.id, confirm: true } : { id: run.id, keep: "all", confirm: true },
    );
    toast.success(
      removeFiles
        ? `Deleted "${run.lora}" and its output files`
        : `Removed "${run.lora}" from run history (files kept)`,
    );
    confirmDelete.value = false;
    deleteFiles.value = false;
    deletePreview.value = null;
    selectedId.value = "";
    await runStore.fetchHistoricalRuns();
  } catch (err) {
    toast.error(err instanceof Error ? err.message : "Failed to delete run");
  } finally {
    deleting.value = false;
  }
}
const dateFormat = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

function sparkline(run: HistoricalRun) {
  const values = run.loss_spark?.length ? run.loss_spark : run.curve?.map(([, loss]) => loss);
  if (!values || values.length < 2) return "";
  let min = Infinity;
  let max = -Infinity;
  for (const value of values) {
    min = Math.min(min, value);
    max = Math.max(max, value);
  }
  return values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * 80;
      const y = max === min ? 12 : 22 - ((v - min) / (max - min)) * 20;
      return x + "," + y;
    })
    .join(" ");
}

const rows = computed(() =>
  props.historicalRuns.map((run) => ({
    run,
    family: run.family_label || run.family,
    date: run.started_at ? dateFormat.format(run.started_at * 1000) : "—",
    time: run.started_at ? timeFormat.format(run.started_at * 1000) : "",
    duration: runDuration(run),
    spark: sparkline(run),
    metrics: runMetrics(run),
  })),
);

const filtered = computed(() => {
  const q = historySearch.value.trim().toLowerCase();
  if (!q) return rows.value;
  return rows.value.filter(({ run, family }) =>
    [run.lora, run.family, family, run.image_folder, run.status].some((v) =>
      v?.toLowerCase().includes(q),
    ),
  );
});
const selected = computed(
  () => filtered.value.find((row) => row.run.id === selectedId.value) ?? filtered.value[0],
);
</script>

<template>
  <div class="history flex min-h-0 flex-col gap-4 overflow-y-auto">
    <section
      class="panel flex flex-col overflow-hidden"
      :class="filtered.length > 3 ? 'min-h-64' : 'shrink-0'"
    >
      <header
        class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-hairline px-4 py-3"
      >
        <h2 class="panel-title">
          Run history <span class="ml-1 font-normal text-muted">{{ filtered.length }}</span>
        </h2>
        <label class="w-90 max-w-full">
          <span class="sr-only">Filter run history</span>
          <BaseInput
            v-model="historySearch"
            type="search"
            size="compact"
            placeholder="Run, model, dataset, status"
          >
            <template #prefix><Search class="size-4" /></template>
          </BaseInput>
        </label>
      </header>
      <div v-if="filtered.length" class="min-h-0 scroll-pt-10 overflow-y-auto">
        <div
          class="history-row sticky top-0 z-1 bg-base-300 py-2 text-caption text-muted"
          aria-hidden="true"
        >
          <span>Run / dataset</span>
          <span class="started">Started</span>
          <span>Status</span>
          <span class="elapsed text-right">Duration</span>
          <span class="epoch text-right">Epoch</span>
          <span class="trend">Loss</span>
          <span class="lowest text-right">Lowest loss</span>
        </div>
        <BaseButton
          v-for="row in filtered"
          :key="row.run.id"
          variant="bare"
          class="history-row"
          :aria-pressed="row.run.id === selected?.run.id"
          @click="selectedId = row.run.id"
        >
          <span class="min-w-0">
            <span class="block truncate font-semibold text-base-content" :title="row.run.lora">{{
              row.run.lora
            }}</span>
            <span
              class="block truncate text-caption font-normal text-muted"
              :title="row.run.image_folder"
              >{{ row.family }} · {{ row.run.image_folder || "—" }}</span
            >
          </span>
          <span class="started text-caption">
            <span class="block text-base-content">{{ row.date }}</span>
            <span class="font-normal text-muted">{{ row.time }}</span>
          </span>
          <span
            class="truncate capitalize text-caption"
            :class="{
              'text-success': ['completed', 'finished', 'done'].includes(row.run.status ?? ''),
              'text-warning': row.run.status === 'stopped',
              'text-error': row.run.status === 'failed',
              'text-primary': row.run.status === 'running',
            }"
            >{{ row.run.status || "Saved" }}</span
          >
          <span class="elapsed text-right tabular-nums"
            ><span class="sr-only">Duration </span>{{ row.duration }}</span
          >
          <span class="epoch text-right font-mono"
            ><span class="sr-only">Epoch </span>{{ row.metrics.epoch ?? "—" }}</span
          >
          <span class="trend">
            <svg
              v-if="row.spark"
              class="w-full h-6 text-primary"
              viewBox="0 0 80 24"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <polyline
                :points="row.spark"
                stroke="currentColor"
                vector-effect="non-scaling-stroke"
                stroke-width="1.5"
                fill="none"
              />
            </svg>
            <template v-else>—</template>
          </span>
          <span class="lowest text-right font-mono text-base-content"
            ><span class="sr-only">Lowest loss </span>{{ formatLoss(row.metrics.loss) }}</span
          >
        </BaseButton>
      </div>
      <p v-else class="p-4 text-xs text-muted">
        {{
          historicalRuns.length ? "No runs match this filter." : "No training runs recorded yet."
        }}
      </p>
    </section>

    <section v-if="selected" class="panel shrink-0">
      <header
        class="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-4 py-3"
      >
        <div class="min-w-0 flex-auto basis-48">
          <h3 class="panel-title truncate" :title="selected.run.lora">{{ selected.run.lora }}</h3>
          <p class="truncate text-caption text-muted" :title="selected.run.image_folder">
            {{ selected.family }} · {{ selected.run.image_folder || "—" }}
          </p>
        </div>
        <div class="flex flex-wrap gap-2">
          <BaseButton size="compact" variant="outline" @click="emit('clone', selected.run)"
            ><Copy class="size-3.5" />Clone to Composer</BaseButton
          >
          <BaseButton size="compact" variant="primary" @click="emit('inspect', selected.run)"
            ><Activity class="size-3.5" />Inspect loss and samples</BaseButton
          >
          <BaseButton
            size="compact"
            variant="error"
            :disabled="deleting"
            @click="openDeleteConfirm(selected.run)"
            ><Trash2 class="size-3.5" />Delete</BaseButton
          >
        </div>
      </header>
      <BaseModal
        :open="confirmDelete"
        title="Delete run?"
        :subtitle="selected.run.lora"
        max-width="md"
        :prevent-close="deleting"
        @close="confirmDelete = false"
      >
        <div class="space-y-3 text-xs">
          <p class="text-subtle">
            Remove <strong class="font-mono text-base-content">{{ selected.run.lora }}</strong> from
            run history. Your checkpoints and previews stay on disk unless you enable the option
            below.
          </p>
          <p
            v-if="hasDuplicateLoraName"
            class="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-caption text-warning"
          >
            Another run in history shares the name <code>{{ selected.run.lora }}</code>. Fizgig
            deletes output files by name rather than run ID, so file deletion is disabled here to
            protect the other run's checkpoints. Only this history row will be removed.
          </p>
          <BaseToggle
            v-else
            v-model="deleteFiles"
            size="compact"
            variant="warning"
            label="Also delete checkpoints, states, and previews"
          />
          <p
            v-if="deletePreview && deleteFiles"
            class="rounded-md border border-error/30 bg-error/10 px-3 py-2 font-mono-num text-caption text-error"
          >
            Will remove {{ deletePreview.checkpoints ?? 0 }} checkpoints ·
            {{ deletePreview.states ?? 0 }} states · {{ deletePreview.previews ?? 0 }} previews
          </p>
        </div>
        <template #footer>
          <div class="flex justify-end gap-2">
            <BaseButton
              size="compact"
              variant="ghost"
              :disabled="deleting"
              @click="confirmDelete = false"
            >
              Cancel
            </BaseButton>
            <BaseButton
              size="compact"
              variant="error"
              :disabled="deleting"
              @click="deleteSelectedRun(selected.run)"
            >
              {{
                deleting ? "Deleting…" : deleteFiles ? "Delete run & files" : "Remove from history"
              }}
            </BaseButton>
          </div>
        </template>
      </BaseModal>
      <div class="details grid gap-5 p-4">
        <RunLossTrend :run="selected.run">
          <p class="text-xs text-muted">No loss curve recorded for this run.</p>
        </RunLossTrend>
        <dl
          class="grid content-start grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-2 text-xs [&>dt]:text-muted [&>dd]:truncate [&>dd]:text-right [&>dd]:font-mono"
        >
          <dt>Lowest loss</dt>
          <dd>
            {{ formatLoss(selected.metrics.loss)
            }}<span v-if="selected.metrics.lowestEpoch != null" class="text-caption text-muted">
              · Ep {{ selected.metrics.lowestEpoch }}</span
            >
          </dd>
          <dt>Epoch</dt>
          <dd>
            {{ selected.metrics.epoch ?? "—"
            }}<template v-if="selected.run.values.MAX_TRAIN_EPOCHS">
              / {{ selected.run.values.MAX_TRAIN_EPOCHS }}</template
            >
          </dd>
          <dt>Learning rate</dt>
          <dd>{{ formatLearnRate(selected.run.values.LEARNING_RATE) }}</dd>
          <dt>Rank</dt>
          <dd>{{ formatDecimal(selected.run.values.NETWORK_DIM, "—") }}</dd>
          <dt>Batch size</dt>
          <dd>{{ formatDecimal(selected.run.values.BATCH_SIZE, "—") }}</dd>
          <dt>Optimizer</dt>
          <dd :title="String(selected.run.values.OPTIMIZER_TYPE ?? '')">
            {{ selected.run.values.OPTIMIZER_TYPE || "—" }}
          </dd>
        </dl>
      </div>
    </section>
  </div>
</template>

<style scoped>
.history {
  container-type: inline-size;
}
.history-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 5rem 5rem 5rem 3rem 4.5rem 5rem;
  align-items: center;
  gap: 0.75rem;
  width: 100%;
  padding-inline: 1rem;
  border-left: 3px solid transparent;
}
.btn.history-row {
  height: auto;
  padding-block: 0.6rem;
  border-radius: 0;
  border-top: 1px solid var(--color-hairline);
  text-align: left;
}
.btn.history-row[aria-pressed="true"] {
  border-left-color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 8%, transparent);
}
@container (min-width: 36rem) {
  .details {
    grid-template-columns: minmax(0, 1fr) minmax(15rem, 32%);
  }
}
@container (width < 44rem) {
  .trend {
    display: none;
  }
  .history-row {
    grid-template-columns: minmax(0, 1fr) 5rem 5rem 5rem 3rem 5rem;
  }
}
@container (width < 40rem) {
  .elapsed,
  .epoch {
    display: none;
  }
  .history-row {
    grid-template-columns: minmax(0, 1fr) 5rem 5rem 5rem;
  }
}
@container (width < 30rem) {
  .started {
    display: none;
  }
  .history-row {
    grid-template-columns: minmax(0, 1fr) 4rem 5rem;
  }
}
@container (width < 23rem) {
  .lowest {
    display: none;
  }
  .history-row {
    grid-template-columns: minmax(0, 1fr) 4rem;
  }
}
</style>
