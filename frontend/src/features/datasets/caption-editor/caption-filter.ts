import { type CaptionEntry } from "@/shared/types";

export type CaptionFilterMode = "all" | "uncaptioned" | "dirty";
export type CaptionUtilityMode = "none" | "autocaption" | "tokens" | "affix" | "replace";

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
): CaptionEntry[] {
  const q = searchQuery.trim().toLowerCase();
  if (!q && filterMode === "all") return entries;
  return entries.filter((item) => {
    if (filterMode === "uncaptioned" && item.caption.trim()) {
      return false;
    }
    if (filterMode === "dirty" && !dirtyPaths.has(item.path)) {
      return false;
    }
    if (!q) return true;
    const currentCaption = editedCaptions[item.path] ?? item.caption;
    return item.name.toLowerCase().includes(q) || currentCaption.toLowerCase().includes(q);
  });
}
