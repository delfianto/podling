import { z } from "zod";
import { type CaptionEntry, type DatasetSummary } from "@/shared/types";

const DatasetItemSchema = z.looseObject({
  name: z.string(),
  path: z.string(),
  count: z.number().optional(),
  pictures: z.number().optional(),
  captioned: z.number().optional(),
  mtime: z.number().optional(),
  time: z.number().optional(),
  size: z.number().optional(),
  media: z.string().optional(),
  thumbs: z.array(z.string()).optional(),
});

const DatasetsEnvelopeSchema = z.object({
  datasets: z.array(DatasetItemSchema).optional().default([]),
});

export function parseDatasetsResponse(raw: unknown): DatasetSummary[] {
  const parsed = DatasetsEnvelopeSchema.safeParse(raw);
  if (!parsed.success) return [];
  return parsed.data.datasets
    .map((d) => ({
      name: d.name,
      path: d.path,
      count: d.count ?? d.pictures ?? 0,
      pictures: d.pictures ?? d.count ?? 0,
      captioned: d.captioned ?? 0,
      mtime: d.mtime ?? d.time,
      size: d.size,
      media: d.media,
      thumbs: d.thumbs,
    }))
    .toSorted((a, b) =>
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }),
    );
}

const CaptionEntrySchema = z.looseObject({
  name: z.string(),
  path: z.string(),
  caption: z
    .string()
    .nullish()
    .transform((value) => value ?? ""),
  width: z.number().optional(),
  height: z.number().optional(),
  removed: z.boolean().optional(),
});

const CaptionsEnvelopeSchema = z.object({
  items: z.array(CaptionEntrySchema).optional(),
  images: z.array(CaptionEntrySchema).optional(),
});

export function parseCaptionEntriesResponse(raw: unknown): CaptionEntry[] {
  const parsed = CaptionsEnvelopeSchema.safeParse(raw);
  if (!parsed.success) return [];
  const list = parsed.data.items ?? parsed.data.images ?? [];
  return list.map((item) => ({
    name: item.name,
    path: item.path,
    caption: item.caption,
    width: item.width,
    height: item.height,
    removed: item.removed,
  }));
}
