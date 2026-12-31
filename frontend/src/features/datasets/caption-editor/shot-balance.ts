import { type CaptionEntry } from "@/shared/types";

export type ShotBalanceBucket =
  | "close-up"
  | "upper-body"
  | "full-body"
  | "unspecified-framing"
  | "front"
  | "three-quarter"
  | "profile"
  | "back"
  | "high-low"
  | "unspecified-angle";

export interface ShotBalanceRecommendation {
  level: "ok" | "info" | "warning";
  message: string;
}

export interface ShotBalanceReport {
  totalImages: number;
  captionedImages: number;
  uncaptionedImages: number;
  framing: {
    closeUp: number;
    upperBody: number;
    fullBody: number;
    unspecified: number;
  };
  angles: {
    front: number;
    threeQuarter: number;
    profile: number;
    back: number;
    highLow: number;
    unspecified: number;
  };
  closeUpRatio: number;
  recommendations: ShotBalanceRecommendation[];
}

const CLOSE_UP_RE =
  /\b(?:close[\s-]?up|head[\s-]?and[\s-]?shoulders|headshot|extreme close[\s-]?up|portrait crop|tight portrait|face crop)\b/i;
const UPPER_BODY_RE =
  /\b(?:upper[\s-]?body|waist[\s-]?up|bust shot|medium shot|half[\s-]?body|chest[\s-]?up|cowboy shot|thigh[\s-]?up|knees?[\s-]?up)\b/i;
const FULL_BODY_RE =
  /\b(?:full[\s-]?body|full[\s-]?length|head[\s-]?to[\s-]?toe|long shot|wide shot)\b/i;

const FRONT_RE =
  /\b(?:front(?:al)? view|straight[\s-]?on|facing (?:the )?(?:camera|viewer)|looking at (?:the )?viewer)\b/i;
const THREE_QUARTER_RE =
  /\b(?:three[\s-]?quarter|3\/4)\s*(?:view|angle|pose|portrait|shot|turn)?\b/i;
const PROFILE_RE = /\b(?:side[\s-]?profile|profile view|from(?: the)? side|side view)\b/i;
const BACK_RE = /\b(?:from behind|back view|rear view|turned away|over[\s-]?the[\s-]?shoulder)\b/i;
const HIGH_LOW_RE =
  /\b(?:high[\s-]?angle|low[\s-]?angle|from above|from below|bird'?s?[\s-]?eye|worm'?s?[\s-]?eye|dutch angle)\b/i;

export function classifyFraming(
  caption: string,
): "close-up" | "upper-body" | "full-body" | "unspecified-framing" {
  if (CLOSE_UP_RE.test(caption)) return "close-up";
  if (UPPER_BODY_RE.test(caption)) return "upper-body";
  if (FULL_BODY_RE.test(caption)) return "full-body";
  return "unspecified-framing";
}

export function classifyAngles(
  caption: string,
): Array<
  Exclude<ShotBalanceBucket, "close-up" | "upper-body" | "full-body" | "unspecified-framing">
> {
  const hits: Array<
    Exclude<ShotBalanceBucket, "close-up" | "upper-body" | "full-body" | "unspecified-framing">
  > = [];
  if (FRONT_RE.test(caption)) hits.push("front");
  if (THREE_QUARTER_RE.test(caption)) hits.push("three-quarter");
  if (PROFILE_RE.test(caption)) hits.push("profile");
  if (BACK_RE.test(caption)) hits.push("back");
  if (HIGH_LOW_RE.test(caption)) hits.push("high-low");
  if (hits.length === 0) hits.push("unspecified-angle");
  return hits;
}

export function matchesBalanceBucket(caption: string, bucket: ShotBalanceBucket): boolean {
  const trimmed = caption.trim();
  if (!trimmed) return false;
  if (
    bucket === "close-up" ||
    bucket === "upper-body" ||
    bucket === "full-body" ||
    bucket === "unspecified-framing"
  ) {
    return classifyFraming(trimmed) === bucket;
  }
  return classifyAngles(trimmed).includes(bucket);
}

export function analyzeShotBalance(
  entries: CaptionEntry[],
  editedCaptions: Record<string, string>,
): ShotBalanceReport {
  const framing = { closeUp: 0, upperBody: 0, fullBody: 0, unspecified: 0 };
  const angles = { front: 0, threeQuarter: 0, profile: 0, back: 0, highLow: 0, unspecified: 0 };
  let captionedImages = 0;

  for (const item of entries) {
    const caption = (editedCaptions[item.path] ?? item.caption).trim();
    if (!caption) continue;
    captionedImages++;
    const frame = classifyFraming(caption);
    if (frame === "close-up") framing.closeUp++;
    else if (frame === "upper-body") framing.upperBody++;
    else if (frame === "full-body") framing.fullBody++;
    else framing.unspecified++;

    for (const angle of classifyAngles(caption)) {
      if (angle === "front") angles.front++;
      else if (angle === "three-quarter") angles.threeQuarter++;
      else if (angle === "profile") angles.profile++;
      else if (angle === "back") angles.back++;
      else if (angle === "high-low") angles.highLow++;
      else angles.unspecified++;
    }
  }

  const closeUpRatio = captionedImages > 0 ? framing.closeUp / captionedImages : 0;
  const recommendations: ShotBalanceRecommendation[] = [];

  if (captionedImages === 0) {
    recommendations.push({
      level: "info",
      message:
        "Caption images first to inspect framing and angle balance for Character LoRA training.",
    });
  } else {
    const untaggedFramingRatio = framing.unspecified / captionedImages;
    if (untaggedFramingRatio > 0.25) {
      recommendations.push({
        level: "warning",
        message: `${framing.unspecified} of ${captionedImages} captions omit explicit framing (close-up, upper body, or full body). Tagging shot scale prevents face crops from biasing body shots.`,
      });
    }

    if (closeUpRatio < 0.15) {
      recommendations.push({
        level: "info",
        message: `Close-up ratio is ${Math.round(closeUpRatio * 100)}% (sweet spot: 20–45%). Consider adding identity face crops via Image prep → Auto Prep (Face Crops).`,
      });
    } else if (closeUpRatio > 0.55) {
      recommendations.push({
        level: "warning",
        message: `Close-up ratio is ${Math.round(closeUpRatio * 100)}% (sweet spot: 20–45%). Too many headshots can bias default generations away from full-body poses.`,
      });
    } else {
      recommendations.push({
        level: "ok",
        message: `Close-up ratio (${Math.round(closeUpRatio * 100)}%) is balanced alongside medium/full-body coverage.`,
      });
    }

    const nonFrontAngles = angles.threeQuarter + angles.profile + angles.back + angles.highLow;
    if (angles.front > 0 && nonFrontAngles === 0) {
      recommendations.push({
        level: "warning",
        message:
          "Only front-facing angles detected. Add three-quarter, side profile, or back views to avoid front-stare rigidity.",
      });
    }
  }

  return {
    totalImages: entries.length,
    captionedImages,
    uncaptionedImages: entries.length - captionedImages,
    framing,
    angles,
    closeUpRatio,
    recommendations,
  };
}
