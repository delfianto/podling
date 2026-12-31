<template>
  <div class="flex h-full min-w-0 flex-col overflow-hidden bg-canvas">
    <header class="workspace-bar workspace-inset border-b">
      <slot name="toolbar" />
    </header>
    <main class="workspace-inset flex min-h-0 flex-1 flex-col overflow-hidden py-3 lg:py-4">
      <slot />
    </main>
    <footer v-if="$slots.footer" class="workspace-bar workspace-inset border-t">
      <slot name="footer" />
    </footer>
  </div>
</template>

<style scoped>
@reference "../../styles/index.css";
.workspace-bar {
  @apply flex shrink-0 flex-wrap items-center justify-between gap-2 border-hairline bg-base-200 py-2.5;
}
</style>
