import { createApp } from "vue";
import { createPinia } from "pinia";
import { createRouter, createWebHistory } from "vue-router";
import App from "./App.vue";
import CockpitPage from "./pages/CockpitPage.vue";
import "./app.css";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", redirect: "/cockpit" },
    { path: "/cockpit", name: "cockpit", component: CockpitPage },
    { path: "/composer", name: "composer", component: () => import("./pages/ComposerPage.vue") },
    { path: "/datasets", name: "datasets", component: () => import("./pages/DatasetsPage.vue") },
    { path: "/workbench", name: "workbench", component: () => import("./pages/WorkbenchPage.vue") },
    { path: "/system", name: "system", component: () => import("./pages/SystemPage.vue") },
  ],
});

const pinia = createPinia();
const app = createApp(App);
app.use(pinia);
app.use(router);
if (import.meta.env.DEV) {
  (window as unknown as { devPinia: unknown }).devPinia = pinia;
}
app.mount("#app");
