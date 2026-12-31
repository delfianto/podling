import { describe, expect, it } from "vitest";
import { fitScale, moveView } from "./image-viewport";

describe("dataset image viewport", () => {
  const image = { width: 2000, height: 1000 };
  const frame = { width: 500, height: 500 };
  const origin = { x: 0, y: 0 };
  const fit = { ...origin, scale: 0.25 };

  it("fits either orientation without stretching small originals", () => {
    expect(fitScale(image, frame)).toBe(0.25);
    expect(fitScale({ width: 1000, height: 2000 }, frame)).toBe(0.25);
    expect(fitScale(frame, image)).toBe(1);
  });

  it("keeps the image point under the cursor or moving pinch center", () => {
    const point = { x: 50, y: 0 };
    expect(moveView(fit, image, frame, 1, point)).toEqual({ scale: 1, x: -150, y: 0 });
    expect(moveView(fit, image, frame, 1, point, { x: 65, y: 5 })).toEqual({
      scale: 1,
      x: -135,
      y: 5,
    });
  });

  it("bounds panning, centers short axes and clamps zoom", () => {
    const drag = { x: 2000, y: -2000 };
    const panned = moveView(fit, image, frame, 1, origin, drag);
    expect(panned).toEqual({ scale: 1, x: 750, y: -250 });
    expect(moveView(fit, image, frame, 0.4, origin, drag)).toEqual({ scale: 0.4, x: 150, y: 0 });
    expect(moveView(panned, image, frame, 0.01, drag)).toEqual(fit);
    expect(moveView(fit, image, frame, 100, origin).scale).toBe(8);
  });
});
