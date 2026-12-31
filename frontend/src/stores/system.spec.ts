import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it } from "vitest";
import { nextTick } from "vue";
import { useSystemStore } from "./system";

describe("workspace appearance", () => {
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
    const values = new Map<string, string>();
    const root = { dataset: { theme: "light" }, setAttribute() {}, removeAttribute() {} };
    Object.defineProperty(globalThis, "document", {
      configurable: true,
      value: { documentElement: root },
    });
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      value: {
        getItem: (key: string) => values.get(key) ?? null,
        setItem: (key: string, value: string) => values.set(key, value),
      },
    });
    setActivePinia(createPinia());
    const system = useSystemStore();
    expect(system.theme).toBe("light");
    expect(values.has("fizgig.ui.theme")).toBe(false);
    system.theme = "dark";
    await nextTick();
    expect(root.dataset.theme).toBe("dark");
    expect(values.get("fizgig.ui.theme")).toBe("dark");
  });
});
