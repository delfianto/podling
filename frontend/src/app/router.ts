import { createRouter, createWebHistory, type Router } from "vue-router";
import CockpitPage from "@/features/cockpit/CockpitPage.vue";

export function createAppRouter(): Router {
  return createRouter({
    history: createWebHistory(),
    routes: [
      { path: "/", redirect: "/cockpit" },
      { path: "/cockpit", name: "cockpit", component: CockpitPage },
      {
        path: "/composer",
        name: "composer",
        component: () => import("@/features/composer/ComposerPage.vue"),
      },
      {
        path: "/datasets",
        name: "datasets",
        component: () => import("@/features/datasets/DatasetsPage.vue"),
      },
      {
        path: "/workbench",
        name: "workbench",
        component: () => import("@/features/workbench/WorkbenchPage.vue"),
      },
      {
        path: "/system",
        name: "system",
        component: () => import("@/features/system/SystemPage.vue"),
      },
    ],
  });
}
