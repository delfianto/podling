<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import { AlertCircle, AlertTriangle, CheckCircle2, X } from "@lucide/vue";

const props = withDefaults(
  defineProps<{
    visible: boolean;
    status?: "success" | "attention" | "warning";
    title?: string;
    message?: string;
    problems?: string[];
    warnings?: string[];
    duration?: number;
    actionLabel?: string;
    paused?: boolean;
    seq?: number;
  }>(),
  {
    status: "success",
    title: "",
    problems: () => [],
    warnings: () => [],
    duration: 5000,
    paused: false,
    seq: 0,
  },
);

const emit = defineEmits<{
  dismiss: [];
  action: [];
  pause: [];
  resume: [];
}>();

function handleKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape" && props.visible) {
    emit("dismiss");
  }
}

onMounted(() => {
  window.addEventListener("keydown", handleKeydown);
});

onUnmounted(() => {
  window.removeEventListener("keydown", handleKeydown);
});

const isSuccess = computed(() => props.status === "success");
const isWarningOnly = computed(
  () =>
    props.status === "warning" ||
    (props.status === "attention" && props.problems.length === 0 && props.warnings.length > 0),
);

const subtitleText = computed(() => {
  if (isSuccess.value) {
    return "Preflight verified • 0 blockers";
  }
  if (props.problems.length > 0 && props.warnings.length > 0) {
    return `${props.problems.length} blocker(s) • ${props.warnings.length} warning(s)`;
  }
  if (props.problems.length > 0) {
    return `${props.problems.length} blocker(s) to resolve`;
  }
  if (props.warnings.length > 0) {
    return `${props.warnings.length} advisory warning(s)`;
  }
  return "Action prevented • See details below";
});
</script>

<template>
  <Teleport to="body">
    <Transition
      enter-active-class="transition duration-300 ease-out"
      enter-from-class="transform -translate-y-3 translate-x-4 opacity-0 scale-95"
      enter-to-class="transform translate-y-0 translate-x-0 opacity-100 scale-100"
      leave-active-class="transition duration-200 ease-in"
      leave-from-class="transform opacity-100 scale-100"
      leave-to-class="transform translate-x-4 opacity-0 scale-95"
    >
      <div
        v-if="visible"
        class="fixed top-14 right-5 z-50 w-96 max-w-[calc(100vw-2.5rem)] overflow-hidden rounded-xl border shadow-2xl backdrop-blur-md select-none"
        :class="
          isSuccess
            ? 'border-success/60 bg-base-200 shadow-success/10 text-base-content'
            : isWarningOnly
              ? 'border-warning/70 bg-base-200 shadow-warning/15 text-base-content'
              : 'border-error/70 bg-base-200 shadow-error/15 text-base-content'
        "
        role="alert"
        aria-live="assertive"
        @mouseenter="emit('pause')"
        @mouseleave="emit('resume')"
      >
        <!-- Main Content Block -->
        <div class="p-4 space-y-3">
          <!-- Header Strip -->
          <div class="flex items-start justify-between gap-3">
            <div class="flex items-center gap-2.5 min-w-0">
              <div
                class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
                :class="
                  isSuccess
                    ? 'bg-success/20 text-success'
                    : isWarningOnly
                      ? 'bg-warning/20 text-warning'
                      : 'bg-error/20 text-error'
                "
              >
                <CheckCircle2 v-if="isSuccess" class="h-5 w-5" />
                <AlertTriangle v-else-if="isWarningOnly" class="h-5 w-5" />
                <AlertCircle v-else class="h-5 w-5" />
              </div>

              <div class="min-w-0">
                <h3
                  class="font-bold text-sm leading-tight truncate"
                  :class="
                    isSuccess ? 'text-success' : isWarningOnly ? 'text-warning' : 'text-error'
                  "
                >
                  {{ title }}
                </h3>
                <p
                  class="text-xs font-mono tracking-tight"
                  :class="
                    isSuccess
                      ? 'text-success/80'
                      : isWarningOnly
                        ? 'text-warning/80'
                        : 'text-error/80'
                  "
                >
                  {{ subtitleText }}
                </p>
              </div>
            </div>

            <!-- Dismiss Button -->
            <button
              type="button"
              class="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-muted transition hover:bg-base-300 hover:text-base-content cursor-pointer"
              title="Dismiss alert (Esc)"
              @click="emit('dismiss')"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <!-- Direct Message (e.g. Conflicted LoRA name or API error) -->
          <div
            v-if="message"
            class="rounded-md border p-2.5 text-xs font-medium leading-relaxed"
            :class="
              isSuccess
                ? 'border-success/30 bg-success/10 text-success'
                : isWarningOnly
                  ? 'border-warning/30 bg-warning/10 text-warning'
                  : 'border-error/30 bg-error/10 text-error'
            "
          >
            {{ message }}
          </div>

          <!-- Blockers / Problems List -->
          <div v-if="problems.length > 0" class="space-y-1.5 pt-1">
            <div class="text-[11px] font-bold uppercase tracking-wider text-error">
              Blockers to Resolve:
            </div>
            <ul class="space-y-1">
              <li
                v-for="(problem, idx) in problems"
                :key="idx"
                class="flex items-start gap-1.5 rounded bg-error/15 px-2.5 py-1.5 font-mono text-xs text-error leading-snug border border-error/30"
              >
                <span class="font-bold shrink-0">•</span>
                <span>{{ problem }}</span>
              </li>
            </ul>
          </div>

          <!-- Warnings List -->
          <div v-if="warnings.length > 0" class="space-y-1.5 pt-1">
            <div class="text-[11px] font-bold uppercase tracking-wider text-warning">
              Advisory Warnings:
            </div>
            <ul class="space-y-1">
              <li
                v-for="(warning, idx) in warnings"
                :key="idx"
                class="flex items-start gap-1.5 rounded bg-warning/15 px-2.5 py-1.5 font-mono text-xs text-warning leading-snug border border-warning/30"
              >
                <span class="font-bold shrink-0">•</span>
                <span>{{ warning }}</span>
              </li>
            </ul>
          </div>

          <!-- Optional Override Action (e.g. Proceed Despite Advisory Warnings) -->
          <div
            v-if="actionLabel"
            class="flex items-center justify-end gap-2 border-t border-hairline/70 pt-2.5"
          >
            <button
              type="button"
              class="btn btn-xs h-7 rounded-md btn-ghost border border-hairline px-2.5 text-xs text-subtle hover:text-base-content cursor-pointer"
              @click="emit('dismiss')"
            >
              Cancel
            </button>
            <button
              type="button"
              class="btn btn-xs h-7 rounded-md border border-warning/50 bg-warning text-warning-content font-semibold px-3 text-xs hover:brightness-105 cursor-pointer"
              @click="emit('action')"
            >
              {{ actionLabel }}
            </button>
          </div>
        </div>

        <!-- Animated Auto-fade Countdown Bar -->
        <div v-if="duration > 0" class="h-0.5 w-full bg-base-300/40 overflow-hidden">
          <div
            :key="seq"
            class="overlay-countdown-bar h-full w-full origin-left"
            :class="isSuccess ? 'bg-success' : isWarningOnly ? 'bg-warning' : 'bg-error'"
            :style="{
              animationDuration: `${duration}ms`,
              animationPlayState: paused ? 'paused' : 'running',
            }"
          />
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.overlay-countdown-bar {
  animation-name: overlay-countdown-shrink;
  animation-timing-function: linear;
  animation-fill-mode: forwards;
}

@keyframes overlay-countdown-shrink {
  from {
    transform: scaleX(1);
  }
  to {
    transform: scaleX(0);
  }
}
</style>
