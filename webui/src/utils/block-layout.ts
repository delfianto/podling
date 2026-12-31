export interface StudioBlockItem {
  id: string;
  label: string;
  shortLabel: string;
  cat: string;
  color: string;
  weight: number;
}

export interface StudioCategoryMaster {
  id: string;
  name: string;
  color: string;
  blockIds: string[];
  master: number;
}

export interface StudioLayoutResponse {
  key?: string;
  name?: string;
  groups?: Array<{
    label: string;
    blocks: Array<{ id: string; label: string; cat?: string; color?: string }>;
  }>;
  masters?: Array<{ cat: string; label: string; color?: string }>;
}

function resolveThemeBlockColor(catLabel: string, fallbackIndex = 0): string {
  const lower = catLabel.toLowerCase();
  if (lower.includes("comp") || (lower.includes("style") && !lower.includes("id"))) {
    return "var(--color-block-style-comp)";
  }
  if (lower.includes("style/id") || lower.includes("style_ident")) {
    return "var(--color-block-style-id)";
  }
  if (lower.includes("id/detail") || lower.includes("ident_details")) {
    return "var(--color-block-id-detail)";
  }
  if (lower.includes("identity") || lower.includes("likeness")) {
    return "var(--color-block-identity)";
  }
  if (lower.includes("detail") || lower.includes("texture")) {
    return "var(--color-block-detail)";
  }
  const palette = [
    "var(--color-block-style-comp)",
    "var(--color-block-style-id)",
    "var(--color-block-identity)",
    "var(--color-block-id-detail)",
    "var(--color-block-detail)",
  ];
  return palette[fallbackIndex % palette.length];
}

export function buildBlockLayout(layout: StudioLayoutResponse) {
  const flatBlocks: StudioBlockItem[] = [];
  const groups = layout.groups ?? [];
  for (const grp of groups) {
    const prefix = groups.length > 1 ? grp.label.charAt(0).toUpperCase() : "";
    for (const blk of grp.blocks) {
      const numMatch = blk.id.match(/(\d+)$/);
      const shortNum = numMatch?.[1] ?? blk.label;
      const catStr = blk.cat || "";
      flatBlocks.push({
        id: blk.id,
        label: `${grp.label} ${blk.label}`.trim(),
        shortLabel: `${prefix}${shortNum}`,
        cat: catStr,
        color: resolveThemeBlockColor(catStr, flatBlocks.length),
        weight: 1.0,
      });
    }
  }

  const masters = layout.masters ?? [];
  if (flatBlocks.length && masters.length) {
    const builtCats: StudioCategoryMaster[] = masters.map((m, idx) => {
      const color = resolveThemeBlockColor(m.label || m.cat, idx);
      const matchingIds = flatBlocks
        .filter((b) => b.cat === m.label || b.cat === m.cat)
        .map((b) => b.id);
      return {
        id: m.cat || m.label,
        name: m.label || m.cat,
        color,
        blockIds: matchingIds,
        master: 1.0,
      };
    });

    return { blocks: flatBlocks, categories: builtCats.filter((cat) => cat.blockIds.length) };
  }
  // Older responses omit master groups. Keep the server block IDs for export.
  const bandDefs = [
    { id: "style_comp", name: "Style & Composition", color: "var(--color-block-style-comp)" },
    { id: "style_id", name: "Style / Identity Overlap", color: "var(--color-block-style-id)" },
    { id: "identity", name: "Core Subject Identity", color: "var(--color-block-identity)" },
    { id: "id_detail", name: "Identity / Anatomy", color: "var(--color-block-id-detail)" },
    { id: "details", name: "Fine Surface & Detail", color: "var(--color-block-detail)" },
  ];

  const categories: StudioCategoryMaster[] = bandDefs.map((band) => ({
    id: band.id,
    name: band.name,
    color: band.color,
    blockIds: [],
    master: 1,
  }));
  const count = flatBlocks.length || 38;
  const blocks = Array.from({ length: count }, (_, i) => {
    const band = categories[Math.floor((i * categories.length) / count)];
    const source = flatBlocks[i];
    const id = source?.id ?? `block_${i}`;
    band.blockIds.push(id);
    return {
      id,
      label: source?.label ?? `Block ${i}`,
      shortLabel: source?.shortLabel ?? String(i),
      cat: band.id,
      color: band.color,
      weight: 1,
    };
  });
  return { blocks, categories: categories.filter((cat) => cat.blockIds.length) };
}
