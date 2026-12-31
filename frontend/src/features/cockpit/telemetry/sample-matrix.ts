import { type SampleItem } from "@/shared/types";

export interface PromptColumn {
  index: number;
  text: string;
}

export function resolveSamplePromptIndex(item?: SampleItem | null): number {
  if (!item) return 0;
  return item.prompt_index ?? item.idx ?? 0;
}

export function collectEpochsDescending(items: SampleItem[]): number[] {
  const epSet = new Set<number>();
  for (const item of items) {
    epSet.add(item.epoch ?? 0);
  }
  return [...epSet].toSorted((a, b) => b - a);
}

export function buildPromptColumns(items: SampleItem[], prompts: string[]): PromptColumn[] {
  const maxPromptIdx = items.reduce(
    (max, item) => Math.max(max, resolveSamplePromptIndex(item)),
    Math.max(0, prompts.length - 1),
  );
  const cols: PromptColumn[] = [];
  for (let i = 0; i <= maxPromptIdx; i++) {
    cols.push({
      index: i,
      text: prompts[i] ?? `Prompt ${i + 1}`,
    });
  }
  return cols;
}

export function filterPromptColumns(
  columns: PromptColumn[],
  selectedPromptFilter: number | "all",
): PromptColumn[] {
  if (selectedPromptFilter === "all") return columns;
  return columns.filter((col) => col.index === selectedPromptFilter);
}

export function buildSampleMatrixMap(items: SampleItem[]): Map<string, SampleItem> {
  const map = new Map<string, SampleItem>();
  for (const item of items) {
    const key = `${item.epoch ?? 0}:${resolveSamplePromptIndex(item)}`;
    if (!map.has(key)) {
      map.set(key, item);
    }
  }
  return map;
}

export function stepCarouselEpoch(
  epochsDescending: number[],
  currentEpoch: number,
  delta: number,
): number {
  const pos = epochsDescending.indexOf(currentEpoch);
  if (pos === -1) return currentEpoch;
  // delta > 0 means next newer epoch (pos - delta), delta < 0 means older epoch
  const targetPos = pos - delta;
  if (targetPos >= 0 && targetPos < epochsDescending.length) {
    return epochsDescending[targetPos];
  }
  return currentEpoch;
}

export function stepPromptIndex(totalPrompts: number, currentIdx: number, delta: number): number {
  if (totalPrompts <= 1) return currentIdx;
  let next = currentIdx + delta;
  if (next < 0) next = totalPrompts - 1;
  if (next >= totalPrompts) next = 0;
  return next;
}

export function stepLightboxEpochSample(
  selectedSample: SampleItem | null,
  epochsDescending: number[],
  matrixMap: Map<string, SampleItem>,
  delta: number,
): SampleItem | null {
  if (!selectedSample) return null;
  const currentEp = selectedSample.epoch ?? 0;
  const pIndex = resolveSamplePromptIndex(selectedSample);
  const sortedAsc = [...epochsDescending].toSorted((a, b) => a - b);
  const pos = sortedAsc.indexOf(currentEp);
  const nextEp = sortedAsc[pos + delta];
  if (nextEp === undefined) return selectedSample;
  return matrixMap.get(`${nextEp}:${pIndex}`) ?? selectedSample;
}
