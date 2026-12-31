import { describe, expect, it, vi } from "vitest";
import { computed, ref } from "vue";
import { intercept } from "@/shared/testing/http";
import { useBulkCaptionTools } from "./use-bulk-caption-tools";

describe("useBulkCaptionTools", () => {
  it("posts trigger checks, affix previews/applies, and find/replace requests", async () => {
    const calls = intercept(() => Response.json({ changed: 2, note: "2 updated" }));
    const reload = vi.fn();
    const tools = useBulkCaptionTools(
      ref("/datasets/test"),
      computed(() => "flux"),
      reload,
    );

    tools.triggerWord.value = "ohwx";
    await tools.checkTriggerTokens();
    expect(calls[0].body).toEqual({
      word: "ohwx",
      trigger: "ohwx",
      family: "flux",
      folder: "/datasets/test",
    });

    tools.prefixText.value = "ohwx, ";
    await tools.runBulkAffix(false);
    expect(reload).not.toHaveBeenCalled();
    await tools.runBulkAffix(true);
    expect(calls[2].body).toEqual({
      folder: "/datasets/test",
      start: "ohwx, ",
      end: "",
      apply: true,
    });
    expect(reload).toHaveBeenCalledTimes(1);

    tools.findText.value = "old";
    tools.replaceText.value = "new";
    await tools.runFindReplace(true);
    expect(reload).toHaveBeenCalledTimes(1);
    await tools.runFindReplace(false);
    expect(calls[4].body).toEqual({
      folder: "/datasets/test",
      find: "old",
      replace: "new",
      dry_run: false,
    });
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
