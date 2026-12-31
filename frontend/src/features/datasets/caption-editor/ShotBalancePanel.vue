<script setup lang="ts">
import { computed } from "vue";
import { AlertTriangle, CheckCircle2, Info, X } from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import { BaseBadge, BaseButton } from "@/shared/ui";
import { analyzeShotBalance, type ShotBalanceBucket } from "./shot-balance";

const props = defineProps<{
  entries: CaptionEntry[];
  editedCaptions: Record<string, string>;
  activeBucket: ShotBalanceBucket | null;
}>();

const emit = defineEmits<{
  "update:activeBucket": [bucket: ShotBalanceBucket | null];
}>();

const report = computed(() => analyzeShotBalance(props.entries, props.editedCaptions));

function pct(count: number): string {
  if (report.value.captionedImages === 0) return "0%";
  return `${Math.round((count / report.value.captionedImages) * 100)}%`;
}

function toggleBucket(bucket: ShotBalanceBucket) {
  emit("update:activeBucket", props.activeBucket === bucket ? null : bucket);
}

const framingItems = computed<Array<{ bucket: ShotBalanceBucket; label: string; count: number }>>(
  () => [
    { bucket: "close-up", label: "Close-up / Portrait", count: report.value.framing.closeUp },
    { bucket: "upper-body", label: "Upper / Medium", count: report.value.framing.upperBody },
    { bucket: "full-body", label: "Full body", count: report.value.framing.fullBody },
    {
      bucket: "unspecified-framing",
      label: "Untagged framing",
      count: report.value.framing.unspecified,
    },
  ],
);

const angleItems = computed<Array<{ bucket: ShotBalanceBucket; label: string; count: number }>>(
  () => [
    { bucket: "front", label: "Front", count: report.value.angles.front },
    { bucket: "three-quarter", label: "3/4 view", count: report.value.angles.threeQuarter },
    { bucket: "profile", label: "Profile", count: report.value.angles.profile },
    { bucket: "back", label: "Back", count: report.value.angles.back },
    { bucket: "high-low", label: "High / Low", count: report.value.angles.highLow },
    {
      bucket: "unspecified-angle",
      label: "Untagged angle",
      count: report.value.angles.unspecified,
    },
  ],
);
</script>

<template>
  <div class="space-y-3">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-2">
        <span class="text-[11px] font-semibold uppercase tracking-wider text-muted">
          Character LoRA Shot Balance
        </span>
        <BaseBadge variant="neutral" size="sm" mono>
          {{ report.captionedImages }} / {{ report.totalImages }} captioned
        </BaseBadge>
        <BaseBadge
          v-if="report.captionedImages > 0"
          :variant="
            report.closeUpRatio >= 0.15 && report.closeUpRatio <= 0.55 ? 'success' : 'warning'
          "
          size="sm"
          mono
        >
          {{ pct(report.framing.closeUp) }} close-ups
        </BaseBadge>
      </div>
      <BaseButton
        v-if="activeBucket"
        size="compact"
        variant="ghost"
        @click="emit('update:activeBucket', null)"
      >
        <template #icon-left><X class="size-3.5" /></template>
        <span>Clear bucket filter</span>
      </BaseButton>
    </div>

    <div class="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <div class="space-y-1.5">
        <div class="text-caption font-semibold text-subtle">Framing (click to filter)</div>
        <div class="flex flex-wrap gap-1.5">
          <BaseButton
            v-for="item in framingItems"
            :key="item.bucket"
            size="compact"
            :variant="activeBucket === item.bucket ? 'primary' : 'outline'"
            :active="activeBucket === item.bucket"
            @click="toggleBucket(item.bucket)"
          >
            <span>{{ item.label }}</span>
            <span class="font-mono-num opacity-80"> {{ item.count }} ({{ pct(item.count) }}) </span>
          </BaseButton>
        </div>
      </div>

      <div class="space-y-1.5">
        <div class="text-caption font-semibold text-subtle">Camera / Head Angle</div>
        <div class="flex flex-wrap gap-1.5">
          <BaseButton
            v-for="item in angleItems"
            :key="item.bucket"
            size="compact"
            :variant="activeBucket === item.bucket ? 'primary' : 'outline'"
            :active="activeBucket === item.bucket"
            @click="toggleBucket(item.bucket)"
          >
            <span>{{ item.label }}</span>
            <span class="font-mono-num opacity-80">{{ item.count }}</span>
          </BaseButton>
        </div>
      </div>
    </div>

    <ul class="space-y-1">
      <li
        v-for="(rec, idx) in report.recommendations"
        :key="idx"
        class="flex items-start gap-2 rounded border border-hairline bg-base-200/80 px-2.5 py-1.5 text-caption"
        :class="{
          'text-success': rec.level === 'ok',
          'text-warning': rec.level === 'warning',
          'text-subtle': rec.level === 'info',
        }"
      >
        <CheckCircle2 v-if="rec.level === 'ok'" class="mt-0.5 size-3.5 shrink-0" />
        <AlertTriangle v-else-if="rec.level === 'warning'" class="mt-0.5 size-3.5 shrink-0" />
        <Info v-else class="mt-0.5 size-3.5 shrink-0 text-info" />
        <span>{{ rec.message }}</span>
      </li>
    </ul>
  </div>
</template>
