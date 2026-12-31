import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it } from "vitest";
import { nextTick } from "vue";
import { intercept } from "@/shared/testing/http";
import { resolveAvailableGpus } from "@/shared/utils/hardware";
import { useSystemStore } from "./system";

function installDomMocks(initialTheme: "light" | "dark" = "light") {
  const values = new Map<string, string>();
  const attrs = new Map<string, string>();
  const root = {
    dataset: { theme: initialTheme },
    setAttribute(name: string, value: string) {
      attrs.set(name, value);
    },
    removeAttribute(name: string) {
      attrs.delete(name);
    },
  };
  Object.defineProperty(globalThis, "document", {
    configurable: true,
    value: { documentElement: root, querySelector: () => null },
  });
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
    },
  });
  return { values, attrs, root };
}

describe("workspace appearance and system preferences", () => {
  const originalDocument = Object.getOwnPropertyDescriptor(globalThis, "document");
  const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");

  afterEach(() => {
    for (const [key, original] of [
      ["document", originalDocument],
      ["localStorage", originalStorage],
    ] as const) {
      if (original) Object.defineProperty(globalThis, key, original);
      else Reflect.deleteProperty(globalThis, key);
    }
  });

  it("keeps the initial palette and persists an explicit switch for the whole document", async () => {
    const { values, root } = installDomMocks("light");
    setActivePinia(createPinia());
    const system = useSystemStore();
    expect(system.theme).toBe("light");
    expect(values.has("fizgig.ui.theme")).toBe(false);
    system.theme = "dark";
    await nextTick();
    expect(root.dataset.theme).toBe("dark");
    expect(values.get("fizgig.ui.theme")).toBe("dark");
  });

  it("persists compact density and cycles font scaling attributes independently", async () => {
    const { values, attrs } = installDomMocks("dark");
    setActivePinia(createPinia());
    const system = useSystemStore();

    expect(attrs.has("data-density")).toBe(false);
    expect(attrs.get("data-font-size")).toBe("large");

    system.toggleDensity();
    await nextTick();
    expect(system.density).toBe("compact");
    expect(attrs.get("data-density")).toBe("compact");
    expect(values.get("fizgig.ui.density")).toBe("compact");

    system.toggleDensity();
    await nextTick();
    expect(attrs.has("data-density")).toBe(false);

    system.cycleFontScale();
    await nextTick();
    expect(system.fontScale).toBe("xlarge");
    expect(attrs.get("data-font-size")).toBe("xlarge");
    expect(values.get("fizgig.ui.fontScale")).toBe("xlarge");

    system.setFontScale("normal");
    await nextTick();
    expect(attrs.get("data-font-size")).toBe("normal");
  });

  it("rejects failed preference writes without overwriting state and handles missing GPUs", async () => {
    installDomMocks("dark");
    setActivePinia(createPinia());
    const system = useSystemStore();
    system.prefs = { cuda_device: "0", keep_me: "yes" };

    const calls = intercept(() => Response.json({ error: "disk full" }, { status: 500 }));
    const ok = await system.updatePrefs({ cuda_device: "1" });
    expect(calls).toHaveLength(1);
    expect(calls[0].url.pathname).toBe("/api/prefs");
    expect(ok).toBe(false);
    expect(system.prefs).toEqual({ cuda_device: "0", keep_me: "yes" });
    expect(resolveAvailableGpus(null, system.prefs)).toEqual([]);
  });

  it("fetches and validates local bundles from /api/v1/system/bundles", async () => {
    installDomMocks("dark");
    setActivePinia(createPinia());
    const system = useSystemStore();

    const calls = intercept(() =>
      Response.json({
        available: true,
        catalogPath: "/etc/fizgig/models.json",
        active: ["sdxl-base"],
        bundles: { "sdxl-base": { family: "sdxl", preferences: {} } },
      }),
    );
    await system.fetchLocalBundles();
    expect(calls[0].url.pathname).toBe("/api/v1/system/bundles");
    expect(system.localBundles?.active).toEqual(["sdxl-base"]);
  });
});
