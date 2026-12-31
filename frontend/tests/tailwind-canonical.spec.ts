import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { __unstable__loadDesignSystem } from "tailwindcss";

const FRONTEND_ROOT = path.resolve(import.meta.dirname, "..");
const SRC_ROOT = path.join(FRONTEND_ROOT, "src");
const CSS_ENTRY = path.join(SRC_ROOT, "styles", "index.css");

const CLASS_ATTR_RE = /(?<![:\w-])(class|:class)\s*=\s*"([^"]*)"/gs;
const STRING_LITERAL_RE = /["']([^"']+)["']/g;

function collectVueFiles(dir: string): string[] {
  if (!fs.existsSync(dir)) return [];
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...collectVueFiles(full));
    } else if (entry.name.endsWith(".vue")) {
      results.push(full);
    }
  }
  return results;
}

describe("tailwind v4 canonical classes", () => {
  it("uses canonical utility class names across all Vue templates", async () => {
    const css = fs.readFileSync(CSS_ENTRY, "utf8");
    const designSystem = await __unstable__loadDesignSystem(css, {
      base: path.dirname(CSS_ENTRY),
      loadStylesheet: async (id, base) => {
        if (id === "tailwindcss") {
          const resolved = path.join(FRONTEND_ROOT, "node_modules", "tailwindcss", "index.css");
          return {
            path: resolved,
            base: path.dirname(resolved),
            content: fs.readFileSync(resolved, "utf8"),
          };
        }
        const candidate = path.join(base, id);
        if ((id.startsWith(".") || fs.existsSync(candidate)) && fs.existsSync(candidate)) {
          return {
            path: candidate,
            base: path.dirname(candidate),
            content: fs.readFileSync(candidate, "utf8"),
          };
        }
        return { path: id, base, content: "" };
      },
      loadModule: async (id, base) => {
        const target = id.startsWith(".") ? path.join(base, id) : id;
        const mod = (await import(target)) as { default?: unknown };
        return { path: id, base, module: mod.default ?? mod };
      },
    });

    const violations: string[] = [];
    const seen = new Set<string>();

    for (const file of collectVueFiles(SRC_ROOT)) {
      const content = fs.readFileSync(file, "utf8");
      const relFile = path.relative(FRONTEND_ROOT, file);

      for (const match of content.matchAll(CLASS_ATTR_RE)) {
        const isStatic = match[1] === "class";
        const raw = match[2] ?? "";
        const line = content.slice(0, match.index ?? 0).split("\n").length;
        const chunks = isStatic ? [raw] : [...raw.matchAll(STRING_LITERAL_RE)].map((m) => m[1]);

        for (const chunk of chunks) {
          if (!chunk) continue;
          const tokens = chunk.split(/\s+/).filter(Boolean);
          if (tokens.length === 0) continue;

          const canonical = designSystem.canonicalizeCandidates(tokens);
          for (let i = 0; i < tokens.length; i += 1) {
            const orig = tokens[i];
            const next = canonical[i];
            if (orig && next && next !== orig) {
              const dedupKey = `${relFile}:${line}:${orig}`;
              if (!seen.has(dedupKey)) {
                seen.add(dedupKey);
                violations.push(`${relFile}:${line}: "${orig}" -> "${next}"`);
              }
            }
          }
        }
      }
    }

    expect(violations).toEqual([]);
  });
});
