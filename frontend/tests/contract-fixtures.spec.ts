import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  parseCaptionApplyResponse,
  parseCaptionJobStatusResponse,
  parseCaptionLatestJobResponse,
  parseCaptionOptionsResponse,
  parseDatasetInspectionResponse,
  parseTrainingPlanResponse,
} from "@/contracts/runtime";
import { parseCaptionEntriesResponse, parseDatasetsResponse } from "@/shared/api/datasets";

interface FixtureEntry {
  domain: string;
  file: string;
  target: string;
  classification: string;
}

const REPO_ROOT = path.resolve(import.meta.dirname, "../..");
const FIXTURES_ROOT = path.join(REPO_ROOT, "contracts/fixtures");

function loadManifest(): FixtureEntry[] {
  const raw = JSON.parse(fs.readFileSync(path.join(FIXTURES_ROOT, "manifest.json"), "utf8")) as {
    fixtures: FixtureEntry[];
  };
  return raw.fixtures;
}

describe("shared JSON contract fixtures", () => {
  it("verifies every classified fixture against frontend runtime parsers", () => {
    const entries = loadManifest();
    expect(entries).toHaveLength(22);

    for (const entry of entries) {
      const rawText = fs.readFileSync(path.join(FIXTURES_ROOT, entry.file), "utf8");
      const isInvalid = entry.classification.startsWith("invalid_");

      if (entry.classification === "invalid_truncated") {
        expect(() => JSON.parse(rawText)).toThrow();
        continue;
      }
      const data: unknown = JSON.parse(rawText);

      switch (entry.target) {
        case "caption_options":
          if (isInvalid) expect(() => parseCaptionOptionsResponse(data)).toThrow();
          else expect(parseCaptionOptionsResponse(data).presets.length).toBeGreaterThan(0);
          break;
        case "caption_status":
          if (isInvalid) expect(() => parseCaptionJobStatusResponse(data)).toThrow();
          else expect(parseCaptionJobStatusResponse(data).id).toBeTruthy();
          break;
        case "caption_latest":
          if (isInvalid) expect(() => parseCaptionLatestJobResponse(data)).toThrow();
          else expect(parseCaptionLatestJobResponse(data).job).toBeNull();
          break;
        case "caption_apply":
          if (isInvalid) expect(() => parseCaptionApplyResponse(data)).toThrow();
          else expect(parseCaptionApplyResponse(data).written).toBe(0);
          break;
        case "dataset_inspection":
          if (isInvalid) expect(() => parseDatasetInspectionResponse(data)).toThrow();
          else expect(parseDatasetInspectionResponse(data).captioned).toBe(0);
          break;
        case "training_plan":
          if (isInvalid) expect(() => parseTrainingPlanResponse(data)).toThrow();
          else expect(Array.isArray(parseTrainingPlanResponse(data).problems)).toBe(true);
          break;
        case "datasets_envelope":
          expect(parseDatasetsResponse(data).length).toBeGreaterThan(0);
          break;
        case "captions_envelope":
          expect(parseCaptionEntriesResponse(data).length).toBeGreaterThan(0);
          break;
        case "caption_start":
          // Start request fixtures are validated by backend strict Pydantic StartJob.
          expect(isInvalid).toBe(true);
          break;
        default:
          throw new Error(`Unhandled fixture target: ${entry.target}`);
      }
    }
  });
});
