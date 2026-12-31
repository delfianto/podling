import { describe, expect, it } from "vitest";
import { isCheckboxValueChecked, isNumericFieldRow, shortenToggleLabel } from "./schema-field-meta";

describe("schema-field-meta", () => {
  it("normalizes checkbox truthy forms strictly", () => {
    expect(isCheckboxValueChecked(true)).toBe(true);
    expect(isCheckboxValueChecked("true")).toBe(true);
    expect(isCheckboxValueChecked("1")).toBe(true);
    expect(isCheckboxValueChecked(1)).toBe(true);
    expect(isCheckboxValueChecked(false)).toBe(false);
    expect(isCheckboxValueChecked("false")).toBe(false);
    expect(isCheckboxValueChecked(0)).toBe(false);
  });

  it("detects numeric schema rows from default or key markers", () => {
    expect(isNumericFieldRow({ key: "CUSTOM", label: "Custom", default: 0, kind: "entry" })).toBe(
      true,
    );
    expect(isNumericFieldRow({ key: "LEARNING_RATE", label: "LR", kind: "entry" })).toBe(true);
    expect(isNumericFieldRow({ key: "MAX_TRAIN_EPOCHS", label: "Epochs", kind: "entry" })).toBe(
      true,
    );
    expect(isNumericFieldRow({ key: "LORA_NAME", label: "Name", kind: "entry" })).toBe(false);
  });

  it("applies toggle label overrides and strips parentheticals and prefixes", () => {
    expect(shortenToggleLabel({ key: "ENABLE_BUCKET", label: "Buckets", kind: "check" })).toBe(
      "Enable Bucketing",
    );
    expect(
      shortenToggleLabel({
        key: "CUSTOM_FLAG",
        label: "Also save logs (slow) — extra",
        kind: "check",
      }),
    ).toBe("save logs");
  });
});
