export type Point = { x: number; y: number };
export type Size = { width: number; height: number };
export type View = Point & { scale: number };

export function fitScale(image: Size, frame: Size) {
  if (!image.width || !image.height || !frame.width || !frame.height) return 1;
  return Math.min(1, frame.width / image.width, frame.height / image.height);
}

// The origin is the center of the viewport. Small axes stay centered.
export function moveView(
  view: View,
  image: Size,
  frame: Size,
  scale: number,
  from: Point,
  to: Point = from,
): View {
  const next = Math.min(8, Math.max(fitScale(image, frame), scale));
  const ratio = next / view.scale;
  function axis(offset: number, start: number, end: number, size: number, available: number) {
    const limit = (size * next - available) / 2;
    if (limit <= 0) return 0;
    return Math.max(-limit, Math.min(limit, end + (offset - start) * ratio));
  }
  return {
    scale: next,
    x: axis(view.x, from.x, to.x, image.width, frame.width),
    y: axis(view.y, from.y, to.y, image.height, frame.height),
  };
}
