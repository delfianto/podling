import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const FRONTEND_ROOT = path.resolve(import.meta.dirname, "..");
const SRC_ROOT = path.join(FRONTEND_ROOT, "src");
const SHARED_ROOT = path.join(SRC_ROOT, "shared");
const CONTRACTS_ROOT = path.join(SRC_ROOT, "contracts");
const FEATURES_ROOT = path.join(SRC_ROOT, "features");

const IMPORT_RE = /\b(?:import|export)\s+(?:[^'"]*?\s+from\s+)?["']([^"']+)["']/g;
const DYNAMIC_IMPORT_RE = /\bimport\s*\(\s*["']([^"']+)["']\s*\)/g;
const FORBIDDEN_SHARED_ENDPOINTS = [
  "/api/dataset-captioner",
  "/api/v1/captioning",
  "/api/v1/training",
  "/api/studio",
  "/api/start",
  "/api/queue",
  "/api/plan",
  "/api/prep",
];
const OBSOLETE_DIRS = [
  "shared",
  "src/pages",
  "src/components",
  "src/composables",
  "src/stores",
  "src/api",
  "src/utils",
];

function collectSourceFiles(dir: string): string[] {
  if (!fs.existsSync(dir)) return [];
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...collectSourceFiles(full));
    } else if (entry.name.endsWith(".ts") || entry.name.endsWith(".vue")) {
      results.push(full);
    }
  }
  return results;
}

function extractSpecifiers(content: string): string[] {
  const specs: string[] = [];
  for (const re of [IMPORT_RE, DYNAMIC_IMPORT_RE]) {
    re.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = re.exec(content)) !== null) {
      if (match[1]) specs.push(match[1]);
    }
  }
  return specs;
}

function resolveFeatureName(fromFile: string, specifier: string): string | null {
  let target: string;
  if (specifier.startsWith("@/features/")) {
    const rest = specifier.slice("@/features/".length);
    return rest.split("/")[0] || null;
  }
  if (specifier.startsWith(".")) {
    target = path.resolve(path.dirname(fromFile), specifier);
  } else {
    return null;
  }
  const rel = path.relative(FEATURES_ROOT, target);
  if (rel.startsWith("..") || path.isAbsolute(rel)) return null;
  return rel.split(path.sep)[0] || null;
}

describe("frontend architecture boundaries", () => {
  it("keeps src/shared independent of features, app shell, Pinia stores, and feature endpoints", () => {
    const violations: string[] = [];
    for (const file of collectSourceFiles(SHARED_ROOT)) {
      const content = fs.readFileSync(file, "utf8");
      const relFile = path.relative(FRONTEND_ROOT, file);

      for (const spec of extractSpecifiers(content)) {
        if (spec === "pinia" || spec.startsWith("@/features") || spec.startsWith("@/app")) {
          violations.push(`${relFile}: forbidden import "${spec}"`);
        } else if (spec.startsWith(".")) {
          const resolved = path.resolve(path.dirname(file), spec);
          const relToShared = path.relative(SHARED_ROOT, resolved);
          if (relToShared.startsWith("..") || path.isAbsolute(relToShared)) {
            violations.push(`${relFile}: relative import escapes src/shared ("${spec}")`);
          }
        }
      }

      if (!file.endsWith(".spec.ts")) {
        for (const endpoint of FORBIDDEN_SHARED_ENDPOINTS) {
          if (content.includes(endpoint)) {
            violations.push(`${relFile}: references feature endpoint "${endpoint}"`);
          }
        }
      }
    }
    expect(violations).toEqual([]);
  });

  it("keeps cross-feature imports acyclic", () => {
    const graph = new Map<string, Set<string>>();
    const features = fs
      .readdirSync(FEATURES_ROOT, { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => entry.name);

    for (const feature of features) {
      const deps = new Set<string>();
      for (const file of collectSourceFiles(path.join(FEATURES_ROOT, feature))) {
        const content = fs.readFileSync(file, "utf8");
        for (const spec of extractSpecifiers(content)) {
          const target = resolveFeatureName(file, spec);
          if (target && target !== feature) deps.add(target);
        }
      }
      graph.set(feature, deps);
    }

    const visiting = new Set<string>();
    const visited = new Set<string>();
    const cycles: string[] = [];

    function visit(node: string, stack: string[]) {
      if (visited.has(node)) return;
      if (visiting.has(node)) {
        const start = stack.indexOf(node);
        cycles.push([...stack.slice(start), node].join(" -> "));
        return;
      }
      visiting.add(node);
      stack.push(node);
      for (const dep of graph.get(node) ?? []) {
        visit(dep, stack);
      }
      stack.pop();
      visiting.delete(node);
      visited.add(node);
    }

    for (const feature of features) {
      visit(feature, []);
    }
    expect(cycles).toEqual([]);
  });

  it("keeps src/contracts independent of features, app shell, and Pinia stores", () => {
    const violations: string[] = [];
    for (const file of collectSourceFiles(CONTRACTS_ROOT)) {
      const content = fs.readFileSync(file, "utf8");
      const relFile = path.relative(FRONTEND_ROOT, file);
      for (const spec of extractSpecifiers(content)) {
        if (spec === "pinia" || spec.startsWith("@/features") || spec.startsWith("@/app")) {
          violations.push(`${relFile}: forbidden import "${spec}"`);
        }
      }
    }
    expect(violations).toEqual([]);
  });

  it("leaves no source files in obsolete legacy directories", () => {
    const leftovers: string[] = [];
    for (const dir of OBSOLETE_DIRS) {
      for (const file of collectSourceFiles(path.join(FRONTEND_ROOT, dir))) {
        leftovers.push(path.relative(FRONTEND_ROOT, file));
      }
    }
    expect(leftovers).toEqual([]);
  });
});
