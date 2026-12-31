<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  Activity,
  FlaskConical,
  Sun,
  Moon,
  Images,
  LogOut,
  Settings,
  SlidersHorizontal,
} from "@lucide/vue";
import { BaseButton } from "@/shared/ui";
import ActiveJobsMenu from "./ActiveJobsMenu.vue";
import TopTelemetryBar from "./TopTelemetryBar.vue";
import { apiPost, hasContainerCsrfToken } from "@/shared/api/client";
import { useComposerStore } from "@/features/composer";
import { useRunStore } from "@/features/cockpit";
import { useSystemStore } from "@/features/system";

const emit = defineEmits<{
  (e: "logged-out"): void;
}>();

const showLogout = hasContainerCsrfToken();

async function handleLogout(): Promise<void> {
  try {
    await apiPost("/api/logout", {}, { skipAuthRedirect: true });
  } catch {
    // Ignore logout transport errors and lock UI
  }
  emit("logged-out");
}

const route = useRoute();
const router = useRouter();
const runStore = useRunStore();
const composerStore = useComposerStore();
const systemStore = useSystemStore();

const navItems = computed(() => [
  {
    name: "Cockpit",
    path: "/cockpit",
    icon: Activity,
    shortcut: "Alt+1",
    badge: runStore.run?.web_queue?.items?.length || 0,
  },
  {
    name: "Composer",
    path: "/composer",
    icon: SlidersHorizontal,
    shortcut: "Alt+2",
    dot: composerStore.modifiedKeys.size > 0,
  },
  {
    name: "Datasets",
    path: "/datasets",
    icon: Images,
    shortcut: "Alt+3",
  },
  {
    name: "Workbench",
    path: "/workbench",
    icon: FlaskConical,
    shortcut: "Alt+4",
  },
]);
</script>

<template>
  <header
    class="flex shrink-0 items-center gap-2 sm:gap-4 xl:gap-8 workspace-inset h-14 border-b border-hairline bg-base-200"
  >
    <router-link to="/cockpit" class="flex items-center gap-2" aria-label="Fizgig home">
      <svg class="size-7 text-primary" viewBox="0 0 28 28" fill="currentColor" aria-hidden="true">
        <path d="M2 8 9 2h18l-7 6zm0 9 7-6h13l-7 6zm0 9 7-6h6l-7 6z" />
      </svg>
      <span class="hidden lg:inline font-semibold tracking-tight text-xl">Fizgig</span>
    </router-link>
    <nav aria-label="Workspaces" class="flex h-full items-stretch gap-1 lg:gap-2">
      <router-link
        v-for="item in navItems"
        :key="item.path"
        :to="item.path"
        :aria-label="item.name"
        :title="`${item.name} (${item.shortcut})`"
        class="flex relative items-center justify-center gap-2 px-2 lg:px-3 text-xs font-medium border-b-2 transition-colors"
        :class="
          route.path === item.path
            ? 'border-primary text-primary'
            : 'border-transparent text-subtle hover:text-base-content hover:bg-surface-hover'
        "
      >
        <component :is="item.icon" class="size-4.5" />
        <span class="hidden md:inline">{{ item.name }}</span>
        <span v-if="item.badge" class="text-caption font-mono text-primary">{{ item.badge }}</span>
        <span
          v-if="item.dot"
          title="Draft modified"
          class="size-1.5 rounded-full bg-primary absolute top-2 right-1"
        />
      </router-link>
    </nav>
    <div class="flex ml-auto items-center min-w-0 gap-0.5 sm:gap-2">
      <ActiveJobsMenu />
      <div class="hidden sm:block"><TopTelemetryBar /></div>
      <BaseButton
        variant="bare"
        size="square-compact"
        :title="systemStore.theme === 'dark' ? 'Use light mode' : 'Use dark mode'"
        @click="systemStore.theme = systemStore.theme === 'dark' ? 'light' : 'dark'"
      >
        <Sun v-if="systemStore.theme === 'dark'" class="size-4.5" /><Moon v-else class="size-4.5" />
      </BaseButton>
      <BaseButton
        variant="bare"
        size="square-compact"
        title="System and display settings (Alt+5)"
        :class="{ 'text-primary bg-primary/10': route.path === '/system' }"
        @click="router.push('/system')"
      >
        <Settings class="size-4.5" />
      </BaseButton>
      <BaseButton
        v-if="showLogout"
        variant="bare"
        size="square-compact"
        title="Sign out"
        @click="handleLogout"
        ><LogOut class="size-4"
      /></BaseButton>
    </div>
  </header>
</template>
