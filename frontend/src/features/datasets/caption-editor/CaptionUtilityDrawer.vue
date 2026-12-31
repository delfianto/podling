<script setup lang="ts">
import { Replace, Sparkles } from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import { BaseButton, BaseInput } from "@/shared/ui";
import AutoCaptionPanel from "../auto-caption/AutoCaptionPanel.vue";
import { type CaptionJobState } from "../auto-caption/use-caption-job";
import ShotBalancePanel from "./ShotBalancePanel.vue";
import { type CaptionUtilityMode } from "./caption-filter";
import { type ShotBalanceBucket } from "./shot-balance";

defineProps<{
  activeUtility: CaptionUtilityMode;
  selectedFolder: string;
  entries: CaptionEntry[];
  captionJob?: CaptionJobState;
  editedCaptions?: Record<string, string>;
  balanceBucket?: ShotBalanceBucket | null;
  dirty: boolean;
  family: string;
  triggerWord: string;
  triggerResult: Record<string, unknown> | null;
  checkingTrigger: boolean;
  prefixText: string;
  suffixText: string;
  affixPreview: { changed?: number; note?: string } | null;
  findText: string;
  replaceText: string;
  dryRunPreview: { changed?: number; note?: string } | null;
}>();

const emit = defineEmits<{
  "update:triggerWord": [value: string];
  "update:prefixText": [value: string];
  "update:suffixText": [value: string];
  "update:findText": [value: string];
  "update:replaceText": [value: string];
  "update:balanceBucket": [bucket: ShotBalanceBucket | null];
  checkTokens: [];
  runAffix: [apply: boolean];
  runReplace: [dryRun: boolean];
  applied: [];
}>();
</script>

<template>
  <div
    v-if="activeUtility !== 'none'"
    class="max-h-[45dvh] overflow-auto border-b border-hairline bg-base-300/60 px-4 py-3 text-xs"
  >
    <AutoCaptionPanel
      v-if="activeUtility === 'autocaption'"
      :folder="selectedFolder"
      :entries="entries"
      :dirty="dirty"
      :state="captionJob"
      @applied="emit('applied')"
    />

    <ShotBalancePanel
      v-else-if="activeUtility === 'balance'"
      :entries="entries"
      :edited-captions="editedCaptions ?? {}"
      :active-bucket="balanceBucket ?? null"
      @update:active-bucket="emit('update:balanceBucket', $event)"
    />

    <div v-else-if="activeUtility === 'tokens'" class="flex flex-wrap items-center gap-2">
      <span class="text-[11px] font-semibold uppercase tracking-wider text-muted">
        Trigger Token Check ({{ family || "krea2" }}):
      </span>
      <div class="w-44">
        <BaseInput
          :model-value="triggerWord"
          size="compact"
          mono
          placeholder="e.g. ohwx, kang_inkyung"
          @update:model-value="emit('update:triggerWord', String($event))"
          @keyup.enter="emit('checkTokens')"
        />
      </div>
      <BaseButton
        size="compact"
        variant="primary"
        :disabled="checkingTrigger || !triggerWord.trim()"
        @click="emit('checkTokens')"
      >
        <template #icon-left><Sparkles class="size-3.5" /></template>
        <span>Inspect Tokens</span>
      </BaseButton>
      <span v-if="triggerResult" class="font-mono text-xs text-info">
        {{
          triggerResult.verdict ||
          triggerResult.note ||
          triggerResult.summary ||
          (Array.isArray(triggerResult.tokens)
            ? `${triggerResult.count ?? triggerResult.tokens.length} token(s): ${triggerResult.tokens.join(" · ")}`
            : JSON.stringify(triggerResult))
        }}
      </span>
    </div>

    <div v-else-if="activeUtility === 'affix'" class="flex flex-wrap items-center gap-2">
      <span class="text-[11px] font-semibold uppercase tracking-wider text-muted">
        Bulk Prepend / Append:
      </span>
      <div class="w-48">
        <BaseInput
          :model-value="prefixText"
          size="compact"
          placeholder="Prepend trigger (e.g. ohwx, )"
          @update:model-value="emit('update:prefixText', String($event))"
        />
      </div>
      <div class="w-48">
        <BaseInput
          :model-value="suffixText"
          size="compact"
          placeholder="Append tag..."
          @update:model-value="emit('update:suffixText', String($event))"
        />
      </div>
      <BaseButton
        size="compact"
        variant="ghost"
        :disabled="!prefixText.trim() && !suffixText.trim()"
        @click="emit('runAffix', false)"
      >
        <span>Preview</span>
      </BaseButton>
      <BaseButton
        size="compact"
        variant="primary"
        :disabled="!prefixText.trim() && !suffixText.trim()"
        @click="emit('runAffix', true)"
      >
        <span>Apply to Dataset</span>
      </BaseButton>
      <span v-if="affixPreview" class="font-mono text-xs text-warning">
        {{ affixPreview.note || `${affixPreview.changed ?? 0} caption(s) affected` }}
      </span>
    </div>

    <div v-else-if="activeUtility === 'replace'" class="flex flex-wrap items-center gap-2">
      <span class="text-[11px] font-semibold uppercase tracking-wider text-muted">
        Bulk Find &amp; Replace:
      </span>
      <div class="w-44">
        <BaseInput
          :model-value="findText"
          size="compact"
          placeholder="Find text..."
          @update:model-value="emit('update:findText', String($event))"
        />
      </div>
      <div class="w-44">
        <BaseInput
          :model-value="replaceText"
          size="compact"
          placeholder="Replace with..."
          @update:model-value="emit('update:replaceText', String($event))"
        />
      </div>
      <BaseButton
        size="compact"
        variant="ghost"
        :disabled="!findText"
        @click="emit('runReplace', true)"
      >
        <span>Dry Run</span>
      </BaseButton>
      <BaseButton
        size="compact"
        variant="primary"
        :disabled="!findText"
        @click="emit('runReplace', false)"
      >
        <template #icon-left><Replace class="size-3.5" /></template>
        <span>Apply</span>
      </BaseButton>
      <span v-if="dryRunPreview" class="font-mono text-xs text-warning">
        {{ dryRunPreview.note || `${dryRunPreview.changed ?? 0} matches` }}
      </span>
    </div>
  </div>
</template>
