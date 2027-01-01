import { type CaptionEntry } from "@/shared/types";
import { matchesBalanceBucket, type ShotBalanceBucket } from "./shot-balance";

export type CaptionFilterMode = "all" | "captioned" | "uncaptioned" | "dirty";
export type CaptionUtilityMode = "none" | "balance" | "tokens" | "affix" | "replace";

export function countCaptionWords(text: string | null | undefined): number {
  if (!text) return 0;
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
}

// Keep uncaptioned counts tied to saved captions so rows stay in place while typing drafts.
export function countUncaptionedEntries(entries: CaptionEntry[]): number {
  return entries.filter((item) => !item.caption.trim()).length;
}

export function filterCaptionEntries(
  entries: CaptionEntry[],
  editedCaptions: Record<string, string>,
  dirtyPaths: ReadonlySet<string>,
  searchQuery: string,
  filterMode: CaptionFilterMode,
  balanceBucket: ShotBalanceBucket | null = null,
): CaptionEntry[] {
  const q = searchQuery.trim().toLowerCase();
  if (!q && filterMode === "all" && !balanceBucket) return entries;
  return entries.filter((item) => {
    if (filterMode === "captioned" && !item.caption.trim() && !dirtyPaths.has(item.path)) {
      return false;
    }
    if (filterMode === "uncaptioned" && item.caption.trim()) {
      return false;
    }
    if (filterMode === "dirty" && !dirtyPaths.has(item.path)) {
      return false;
    }
    const currentCaption = editedCaptions[item.path] ?? item.caption;
    if (balanceBucket && !matchesBalanceBucket(currentCaption, balanceBucket)) {
      return false;
    }
    if (!q) return true;
    return item.name.toLowerCase().includes(q) || currentCaption.toLowerCase().includes(q);
  });
}
