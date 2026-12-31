<script setup lang="ts">
import { ref, watch } from "vue";
import { ChevronDown, ChevronRight, RefreshCw } from "@lucide/vue";
import { apiGet } from "@/shared/api/client";
import { BaseBadge, BaseButton, BasePillGroup } from "@/shared/ui";

interface TraceItem {
  name: string;
  evidence: string[];
  draft: string | null;
  long: string | null;
  short: string | null;
  taggy: string | null;
  error: string | null;
}

interface TraceResponse {
  total: number;
  items: TraceItem[];
}

const props = defineProps<{
  jobId: string;
  failedCount: number;
}>();

const open = ref(false);
const filter = ref<"latest" | "failed" | "all">("latest");
const loading = ref(false);
const error = ref("");
const total = ref(0);
const items = ref<TraceItem[]>([]);

async function loadTrace() {
  if (!props.jobId) return;
  loading.value = true;
  error.value = "";
  try {
    const res = await apiGet<TraceResponse>(`/api/v1/captioning/jobs/${props.jobId}/images`, {
      filter: filter.value,
      limit: 20,
      offset: 0,
    });
    items.value = Array.isArray(res.items) ? res.items : [];
    total.value = typeof res.total === "number" ? res.total : items.value.length;
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    loading.value = false;
  }
}

watch([open, filter, () => props.jobId], ([isOpen]) => {
  if (isOpen) void loadTrace();
});
</script>

<template>
  <div class="border-t border-hairline pt-2">
    <div class="flex items-center justify-between gap-2">
      <button
        type="button"
        class="flex items-center gap-1.5 text-xs font-medium text-subtle hover:text-base-content"
        :aria-expanded="open"
        @click="open = !open"
      >
        <ChevronDown v-if="open" class="size-3.5" />
        <ChevronRight v-else class="size-3.5" />
        <span>Stage Trace</span>
        <BaseBadge v-if="failedCount > 0" variant="error" mono>{{ failedCount }} failed</BaseBadge>
      </button>

      <div v-if="open" class="flex items-center gap-1.5">
        <BasePillGroup
          v-model="filter"
          :options="[
            { value: 'latest', label: 'Latest' },
            { value: 'failed', label: `Failed (${failedCount})`, variant: 'warning' },
            { value: 'all', label: 'All' },
          ]"
        />
        <BaseButton
          variant="bare"
          size="square-compact"
          title="Refresh trace"
          :disabled="loading"
          @click="loadTrace"
        >
          <RefreshCw class="size-3.5" :class="{ 'animate-spin': loading }" />
        </BaseButton>
      </div>
    </div>

    <div v-if="open" class="mt-2 space-y-2">
      <p v-if="error" class="text-xs text-error">{{ error }}</p>
      <p v-else-if="!loading && items.length === 0" class="text-xs text-muted">
        No matching image trace entries yet.
      </p>
      <ul v-else class="max-h-72 space-y-2 overflow-y-auto pr-1 text-xs">
        <li
          v-for="item in items"
          :key="item.name"
          class="space-y-1.5 rounded-md border border-hairline bg-base-100/80 p-2.5"
        >
          <div class="flex items-center justify-between gap-2">
            <span class="truncate font-mono font-semibold text-base-content">{{ item.name }}</span>
            <BaseBadge v-if="item.error" variant="error" mono>error</BaseBadge>
            <BaseBadge v-else-if="item.short" variant="success" mono>formatted</BaseBadge>
            <BaseBadge v-else-if="item.draft" variant="info" mono>distilled</BaseBadge>
            <BaseBadge v-else-if="item.evidence.length" variant="neutral" mono>witnessed</BaseBadge>
          </div>

          <p v-if="item.error" class="font-mono text-caption text-error wrap-anywhere">
            {{ item.error }}
          </p>

          <details v-if="item.evidence.length" class="text-caption text-muted">
            <summary class="cursor-pointer select-none hover:text-base-content">
              Witnesses ({{ item.evidence.length }})
            </summary>
            <div class="mt-1 space-y-1 pl-2 border-l border-hairline">
              <p v-for="(ev, idx) in item.evidence" :key="idx" class="leading-relaxed">
                <strong class="text-subtle">W{{ idx + 1 }}:</strong> {{ ev }}
              </p>
            </div>
          </details>

          <p v-if="item.draft" class="text-caption text-subtle leading-relaxed">
            <strong class="text-muted">Draft:</strong> {{ item.draft }}
          </p>
          <p v-if="item.long" class="text-caption text-base-content leading-relaxed">
            <strong class="text-muted">Long:</strong> {{ item.long }}
          </p>
          <p v-if="item.short" class="text-caption text-subtle leading-relaxed">
            <strong class="text-muted">Short:</strong> {{ item.short }}
          </p>
        </li>
      </ul>
      <p v-if="total > items.length" class="text-caption text-muted">
        Showing {{ items.length }} of {{ total }} entries.
      </p>
    </div>
  </div>
</template>
