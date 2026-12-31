import { describe, expect, it } from "vitest";
import { effectScope, ref } from "vue";
import { intercept } from "@/shared/testing/http";
import { isPrepRunning, useImagePrep } from "./use-image-prep";

describe("useImagePrep face settings, face test preview, and live Fizgig status", () => {
  it("supports both legacy boolean running and Fizgig state=running log payloads", () => {
    expect(isPrepRunning({ running: true })).toBe(true);
    expect(isPrepRunning({ state: "running" })).toBe(true);
    expect(isPrepRunning({ state: "idle" })).toBe(false);
    expect(isPrepRunning({ running: false, state: "done" })).toBe(false);
  });

  it("auto-pairs YOLO with DINOv2 on face_settings change, disables gender targets, and tests a photo", async () => {
    const calls = intercept((req) => {
      if (req.url.pathname === "/api/prep/options") {
        return Response.json({
          modes: ["Auto Prep (Face Crops)", "Resize Only"],
          megapixels: ["0.5", "1.0"],
          faces: ["Largest Face", "Largest Male Face", "Largest Female Face"],
          face_tools: true,
          face_settings: {
            detector: "insightface",
            identity: "adaface",
            yolo_model: "",
            auto_threshold: 0.5,
            detectors: [
              ["insightface", "People (InsightFace)"],
              ["yolo", "Anime/drawn (YOLO)"],
              ["auto", "Both"],
            ],
            identities: [
              ["adaface", "People (AdaFace)"],
              ["dinov2", "Anime/drawn (DINOv2)"],
              ["auto", "Auto"],
            ],
            finder: "InsightFace (people)",
            has_gender: true,
            insightface: true,
            local_model: "/models/fdetailer.onnx",
          },
        });
      }
      if (req.url.pathname === "/api/prep/summary") {
        return Response.json({ count: 4, lines: ["Prepare 4 images"] });
      }
      if (req.url.pathname === "/api/prep/status") {
        return Response.json({
          state: "running",
          folder: "/datasets/char",
          log: "Cropped shot_01.jpg\n",
          size: 18,
        });
      }
      if (req.url.pathname === "/api/prep/face_settings") {
        expect(req.body).toEqual({ detector: "yolo", identity: "dinov2" });
        return Response.json({
          detector: "yolo",
          identity: "dinov2",
          yolo_model: "",
          auto_threshold: 0.5,
          detectors: [
            ["insightface", "People (InsightFace)"],
            ["yolo", "Anime/drawn (YOLO)"],
          ],
          identities: [
            ["adaface", "People (AdaFace)"],
            ["dinov2", "Anime/drawn (DINOv2)"],
          ],
          finder: "YOLO (anime)",
          has_gender: false,
          insightface: true,
          local_model: "/models/fdetailer.onnx",
        });
      }
      if (req.url.pathname === "/api/prep/test") {
        return Response.json({
          image: "data:image/jpeg;base64,AA==",
          finder: "YOLO (anime)",
          faces: [{ gender: "unknown", area: 12000, selected: true }],
        });
      }
      throw new Error(`Unexpected request: ${req.url.pathname}`);
    });

    const scope = effectScope();
    const prep = scope.run(() => useImagePrep(ref("/datasets/char"), () => {}))!;
    // Seed initial face settings as fetchPrepOptions does when mounted.
    prep.faceSettings.value = {
      detector: "insightface",
      identity: "adaface",
      yolo_model: "",
      auto_threshold: 0.5,
      detectors: [
        ["insightface", "People (InsightFace)"],
        ["yolo", "Anime/drawn (YOLO)"],
      ],
      identities: [
        ["adaface", "People (AdaFace)"],
        ["dinov2", "Anime/drawn (DINOv2)"],
      ],
      finder: "InsightFace (people)",
      has_gender: true,
      insightface: true,
      local_model: "/models/fdetailer.onnx",
    };
    prep.selectedFace.value = "Largest Female Face";
    await prep.updateFaceSettings({ detector: "yolo" });
    expect(prep.faceSettings.value?.detector).toBe("yolo");
    expect(prep.faceSettings.value?.identity).toBe("dinov2");
    expect(prep.selectedFace.value).toBe("Largest Face");
    expect(prep.faceSettingsMessage.value).toContain("DINOv2");

    await prep.testFaceOnImage("/datasets/char/a.jpg");
    expect(prep.faceTestResult.value?.faces).toHaveLength(1);
    expect(calls.some((c) => c.url.pathname === "/api/prep/test")).toBe(true);
    scope.stop();
  });
});
