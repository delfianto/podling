export type GridMode = "sheet" | "strip" | "captions";

export function gridLayout(mode: GridMode, width: number) {
  // Reserve a fixed label line and gutter so unloaded thumbnails never move the scroll position.
  const horizontal = mode === "strip";
  const captions = mode === "captions";
  const gap = 12;
  const columns = horizontal
    ? 1
    : Math.max(1, Math.floor((width + gap) / ((captions ? 440 : 124) + gap)));
  const cellWidth = horizontal ? 125 : Math.max(0, (width + gap) / columns - gap);
  const cellHeight = captions ? 146 : Math.round(cellWidth * 1.25) + 28;
  const stride = horizontal ? cellWidth + gap : cellHeight + (captions ? 12 : 16);
  return { gap, horizontal, columns, cellWidth, cellHeight, stride };
}

export function gridRange(
  count: number,
  columns: number,
  stride: number,
  offset: number,
  extent: number,
) {
  const totalRows = Math.ceil(count / columns);
  const total = totalRows * stride;
  const scroll = Math.max(0, Math.min(offset, total - extent));
  const first = Math.max(0, Math.floor(scroll / stride) - 2);
  const last = Math.min(totalRows, Math.ceil((scroll + extent) / stride) + 2);
  return {
    start: first * columns,
    end: Math.min(count, last * columns),
    total,
  };
}
