import { buildBrowserApiUrl } from "@/shared/api/client";

export function royaleImageUrl(index: number, gen: string): string {
  return buildBrowserApiUrl("/api/royale/image", { i: index, gen });
}

export function profilerReportUrl(reportPath: string): string {
  return buildBrowserApiUrl("/api/profile/report", { path: reportPath });
}
