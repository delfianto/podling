import { expect, test as base } from "@playwright/test";

const folder = "/datasets/studies";
const size = 10000;
const entries = Array.from({ length: size }, (_, i) => {
  const name = `frame_${String(i + 1).padStart(5, "0")}.jpg`;
  return {
    name,
    path: folder + "/" + name,
    caption: i < 10 ? "hills at sunset" : "",
    ...(i === 0 ? { width: 1024, height: 768 } : {}),
  };
});
const family = {
  key: "krea2",
  display_name: "Krea",
  presets: [],
  form: { presets: [], sections: [] },
};
const history = {
  id: "archived",
  lora: "saved-run",
  image_folder: folder,
  family: family.key,
  output_dir: "/output",
  status: "completed",
  values: { LORA_NAME: "saved-run" },
};

interface Worker {
  writes: { path: string; body: Record<string, unknown> }[];
  thumbnails: Set<string>;
  originals: Set<string>;
  plan: { ok: boolean; problems: string[]; warnings: string[] };
  failOriginal: boolean;
}

// Serve only the built application and synthetic data. A test can never reach a real worker.
const test = base.extend<{ workerApi: Worker }>({
  workerApi: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      const worker: Worker = {
        writes: [],
        thumbnails: new Set(),
        originals: new Set(),
        plan: { ok: true, problems: [], warnings: [] },
        failOriginal: false,
      };
      const fixtures: Record<string, unknown> = {
        "/api/schema": { families: [family] },
        "/api/run": { running: false, state: "idle", web_queue: { held: true, items: [] } },
        "/api/runs": { runs: [history] },
        "/api/datasets": {
          datasets: [
            { name: "studies", pictures: size, captioned: 10, path: folder },
            { name: "ready", pictures: 1, captioned: 1, path: "/datasets/ready" },
          ],
        },
        "/api/captions": { items: entries },
        "/api/v1/datasets/entries": { items: entries },
        "/api/dataset-captioner/options": { presets: [] },
        "/api/dataset-captioner/latest": { job: null },
        "/api/v1/captioning/options": { presets: [] },
        "/api/v1/captioning/jobs/latest": { job: null },
        "/api/prep/summary": { count: size, lines: ["Prepare copies"] },
        "/api/prep/status": { running: false },
        "/api/form/state": { hidden: [], disabled: [], notes: {}, placeholders: {} },
        "/api/checkpoints": {
          items: ["alpha", "beta"].map((id) => ({
            name: id + ".safetensors",
            path: "/output/" + id + ".safetensors",
            run: id,
          })),
        },
        "/api/studio/lorafamily": { key: family.key },
        "/api/studio/layout": {
          groups: [{ label: "Body", blocks: [{ id: "layer_4", label: "Detail" }] }],
        },
      };
      await page.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        const path = url.pathname;
        if (url.origin !== "http://workspace.invalid") return route.abort();
        if (/^\/assets\/[\w.-]+$/.test(path)) return route.fulfill({ path: "dist" + path });
        if (request.resourceType() === "document")
          return route.fulfill({ path: "dist/index.html" });
        if (path === "/api/thumb" || path === "/api/media") {
          const full = path === "/api/media";
          (full ? worker.originals : worker.thumbnails).add(url.searchParams.get("path") ?? "");
          if (full && worker.failOriginal) return route.fulfill({ status: 404, body: "missing" });
          const w = full ? 2400 : 240;
          return route.fulfill({
            contentType: "image/svg+xml",
            body: `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${w * 1.25}"><rect width="100%" height="100%" fill="#086"/></svg>`,
          });
        }
        if (request.method() === "POST" && path !== "/api/form/state" && path !== "/api/plan") {
          worker.writes.push({ path, body: request.postDataJSON() });
        }
        return route.fulfill({
          json: path === "/api/plan" ? worker.plan : (fixtures[path] ?? { ok: true }),
        });
      });
      await use(worker);
      expect(errors).toEqual([]);
    },
    { auto: true },
  ],
});

test("10,000 images stay virtualized and the viewer follows selection and filters", async ({
  page,
  workerApi,
}) => {
  await page.goto("/datasets");
  const sheet = page.getByRole("region", { name: "Contact sheet" });
  const grid = sheet.locator(".virtual-grid");
  const preview = page.getByTitle("View original");
  await expect(preview.locator("img")).toHaveJSProperty("naturalWidth", 2400);
  await expect(page.getByText("1 / 10")).toBeVisible();
  await sheet.getByRole("button", { name: "All 10000" }).click();
  expect(workerApi.originals.size).toBe(1);
  expect(workerApi.thumbnails.size).toBeLessThan(100);
  for (const position of [0.5, 1, 0, 1]) {
    await grid.evaluate((el, p) => {
      el.scrollTop = p * (el.scrollHeight - el.clientHeight);
    }, position);
    const expected = entries[Math.min(size - 1, Math.floor(position * size))];
    await expect(grid.getByTitle(expected.name)).toBeAttached();
    expect(await grid.locator("img").count()).toBeLessThan(100);
  }
  expect(workerApi.originals.size).toBe(1);
  await grid.getByTitle("frame_10000.jpg").dblclick();
  const dialog = page.getByRole("dialog");
  const image = dialog.locator("img");
  await expect(dialog.getByRole("button", { name: "Next image" })).toBeDisabled();
  await expect(image).toHaveAttribute("alt", "frame_10000.jpg");
  await page.keyboard.press("ArrowLeft");
  await expect(image).toHaveAttribute("alt", "frame_09999.jpg");
  await expect(image).toBeVisible();
  const fitted = await image.boundingBox();
  await image.hover({ force: true });
  await page.mouse.wheel(0, -200);
  await expect
    .poll(async () => (await image.boundingBox())?.height)
    .toBeGreaterThan(fitted!.height);
  await page.keyboard.press("1");
  await expect(image).toHaveCSS("width", "2400px");
  const before = await image.boundingBox();
  await page.mouse.move(600, 420);
  await page.mouse.down();
  await page.mouse.move(720, 470, { steps: 4 });
  await page.mouse.up();
  await expect.poll(async () => (await image.boundingBox())?.x).toBeCloseTo(before!.x + 120, 0);
  await page.keyboard.press("0");
  await expect.poll(async () => (await image.boundingBox())?.height).toBeCloseTo(fitted!.height, 0);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(grid.getByTitle("frame_09999.jpg")).toHaveAttribute("aria-pressed", "true");
  await sheet.getByPlaceholder("Image or caption…").fill("frame_0001");
  await expect(grid.getByTitle("frame_00010.jpg")).toBeInViewport();
  await preview.click();
  await expect(dialog.getByText("1 / 10")).toBeVisible();
  await dialog.getByRole("button", { name: "Next image" }).click();
  await expect(image).toHaveAttribute("alt", "frame_00011.jpg");
  expect(workerApi.writes).toEqual([]);
});

test("fallback is labeled when the original cannot be decoded", async ({ page, workerApi }) => {
  workerApi.failOriginal = true;
  await page.goto("/datasets");
  await expect(page.getByText("Original unavailable · thumbnail")).toBeVisible();
  await page.getByTitle("View original").click();
  await expect(
    page.getByRole("dialog").getByText("Original unavailable · thumbnail"),
  ).toBeVisible();
});

test("caption drafts survive row recycling and save to their original file", async ({
  page,
  workerApi,
}) => {
  await page.goto("/datasets?tab=captions&dataset=studies");
  const grid = page.locator(".virtual-grid");
  const first = grid.locator("textarea").first();
  await first.fill("new draft");
  await grid.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  await expect(grid.getByText("frame_10000.jpg")).toBeInViewport();
  expect(await grid.locator("textarea").count()).toBeLessThan(40);
  await expect(grid.getByText("frame_00001.jpg")).toHaveCount(0);
  await grid.evaluate((el) => {
    el.scrollTop = 0;
  });
  await expect(first).toHaveValue("new draft");
  await expect(page.getByRole("button", { name: "Token Check" }).locator("..")).toHaveCSS(
    "flex-wrap",
    "wrap",
  );
  await page.locator("html").evaluate((el) => {
    el.setAttribute("data-theme", "light");
  });
  await expect(grid.getByText("1024×768")).toHaveCSS("color", "rgb(255, 255, 255)");
  await page.locator("html").evaluate((el) => {
    el.setAttribute("data-theme", "dark");
  });
  expect(workerApi.writes).toEqual([]);
  await first.press("Control+s");
  await expect(page.getByText("Unsaved (0)")).toBeVisible();
  expect(workerApi.writes).toEqual([
    {
      path: "/api/captions/save",
      body: { folder, name: entries[0].name, path: entries[0].path, caption: "new draft" },
    },
  ]);
});

test("image prep invalidates confirmation when the overwrite option changes", async ({
  page,
  workerApi,
}) => {
  await page.goto("/datasets?tab=prep&dataset=studies");
  const run = page.getByRole("button", { name: "Run Image Prep" });
  const confirm = page.getByRole("button", { name: "Confirm & Start" });
  await run.click();
  await expect(confirm).toBeVisible();
  await page.getByRole("switch").last().click();
  await expect(confirm).toHaveCount(0);
  await expect(run).toBeEnabled();
  expect(workerApi.writes).toEqual([]);
  await run.click();
  await confirm.click();
  await expect.poll(() => workerApi.writes.length).toBe(1);
  expect(workerApi.writes[0]).toMatchObject({
    path: "/api/prep/run",
    body: { folder, replace: true },
  });
});

test("composer blocks incomplete datasets and rechecks warnings before queueing", async ({
  page,
  workerApi,
}) => {
  workerApi.plan.warnings = ["Review memory"];
  await page.goto("/composer");
  const queue = page.getByRole("button", { name: "Add to Queue" });
  await expect(queue).toBeEnabled();
  await page.locator(".dataset-row").filter({ hasText: "studies" }).click();
  await expect(queue).toBeDisabled();
  await expect(page.getByRole("button", { name: "Start Training" })).toBeDisabled();
  await page.locator(".dataset-row").filter({ hasText: "ready" }).click();
  await queue.click();
  await page.getByRole("button", { name: "Submit Job to Queue" }).click();
  const proceed = page.getByRole("button", { name: "Queue Anyway" });
  await expect(proceed).toBeVisible();
  expect(workerApi.writes).toEqual([]);
  await proceed.click();
  await expect.poll(() => workerApi.writes.length).toBe(1);
  expect(workerApi.writes[0]).toMatchObject({
    path: "/api/queue/add",
    body: { family: "krea2", image_folder: "/datasets/ready" },
  });
});

test("history deep link survives layout changes without releasing the queue", async ({
  page,
  workerApi,
}) => {
  await page.goto("/cockpit?tab=history");
  const queue = page.getByRole("heading", { name: /Training queue/ });
  const historyPanel = page.getByRole("heading", { name: /Run history/ });
  await expect(queue).toBeVisible();
  await expect(historyPanel).toBeVisible();
  await page.setViewportSize({ width: 1130, height: 800 });
  await expect(queue).toBeHidden();
  await expect(historyPanel).toBeVisible();
  await page.getByPlaceholder("Run, model, dataset, status").fill("absent");
  await expect(page.getByText("saved-run")).toHaveCount(0);
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(queue).toBeVisible();
  await expect(page).toHaveURL(/tab=history/);
  expect(workerApi.writes).toEqual([]);
});

test("workbench exports the selected source with server block IDs and resets on switch", async ({
  page,
  workerApi,
}) => {
  await page.goto("/workbench");
  const target = page.getByLabel("Target LoRA");
  await expect(target).toHaveValue("/output/alpha.safetensors");
  const weight = page.locator('input[type="number"]').first();
  await expect(weight).toBeEnabled();
  await weight.fill("1.25");
  await page.getByRole("button", { name: "Export weighted LoRA" }).click();
  await expect.poll(() => workerApi.writes.length).toBe(1);
  expect(workerApi.writes[0]).toMatchObject({
    path: "/api/studio/save",
    body: {
      out: "/output/alpha_eq.safetensors",
      overwrite: false,
      state: { primary: "/output/alpha.safetensors", family: "krea2", blocks: { layer_4: 1.25 } },
    },
  });
  const overwrite = page.getByRole("switch", { name: "Allow overwriting existing file" });
  await overwrite.click();
  await expect(overwrite).toBeChecked();
  await target.selectOption("/output/beta.safetensors");
  await expect(weight).toHaveValue("1");
  await expect(overwrite).not.toBeChecked();
  await page.getByRole("button", { name: "Profiler" }).click();
  await expect(page).toHaveURL(/tool=profiler/);
  await expect(page.getByRole("heading", { name: "Block profiler" })).toBeVisible();
  await page.getByRole("button", { name: "Metadata" }).click();
  await expect(page).toHaveURL(/tool=metadata/);
  await expect(page.getByLabel("Target LoRA")).toHaveValue("/output/beta.safetensors");
});

test("workbench locks block weight edits while the selected LoRA layout is loading", async ({
  page,
}) => {
  let releaseFamily!: () => void;
  const familyGate = new Promise<void>((resolve) => {
    releaseFamily = resolve;
  });
  let familyRequested!: () => void;
  const familySeen = new Promise<void>((resolve) => {
    familyRequested = resolve;
  });
  await page.route("**/api/studio/lorafamily*", async (route) => {
    familyRequested();
    await familyGate;
    await route.fulfill({ json: { key: family.key } });
  });
  await page.goto("/workbench");
  await familySeen;
  const weight = page.locator('input[type="number"]').first();
  await expect(weight).toBeVisible();
  await expect(weight).toBeDisabled();
  await expect(page.getByRole("button", { name: "Export weighted LoRA" })).toBeDisabled();
  releaseFamily();
  await expect(weight).toBeEnabled();
  await expect(page.getByRole("button", { name: "Export weighted LoRA" })).toBeEnabled();
});

test("a rejected login stays on the gate until the session is established", async ({
  page,
  workerApi,
}) => {
  let signedIn = false;
  await page.route("**/api/state", (route) =>
    route.fulfill({
      status: signedIn ? 200 : 401,
      json: signedIn ? {} : { error: "login required" },
    }),
  );
  await page.route("**/api/login", (route) => {
    signedIn = route.request().postDataJSON().password === "fixture";
    return route.fulfill({ status: signedIn ? 200 : 401, json: { ok: signedIn } });
  });
  await page.goto("/datasets");
  const password = page.locator('input[type="password"]');
  await password.fill("wrong");
  await password.press("Enter");
  await expect(page.getByText(/Invalid password/)).toBeVisible();
  expect(workerApi.thumbnails.size).toBe(0);
  await password.fill("fixture");
  await password.press("Enter");
  await expect(page.getByTitle("View original")).toBeVisible();
  await expect(password).toHaveCount(0);
});

test("a failed prep job leaves the UI ready for a new review", async ({ page, workerApi }) => {
  await page.route("**/api/prep/status*", (route) =>
    route.fulfill({
      json: workerApi.writes.length
        ? { running: false, error: "write failed" }
        : { running: false },
    }),
  );
  await page.goto("/datasets?tab=prep&dataset=studies");
  const run = page.getByRole("button", { name: "Run Image Prep" });
  await run.click();
  await page.getByRole("button", { name: "Confirm & Start" }).click();
  await expect(page.getByText("write failed", { exact: true })).toBeVisible();
  await expect(run).toBeEnabled();
  expect(workerApi.writes).toHaveLength(1);
});

test("auto-caption tab polls to completion and blocks apply while drafts are dirty", async ({
  page,
  workerApi,
}) => {
  let polled = 0;
  await page.route("**/api/v1/captioning/options*", (route) =>
    route.fulfill({
      json: { presets: [{ id: "detailed", label: "Detailed", variants: ["long", "short"] }] },
    }),
  );
  await page.route("**/api/v1/captioning/jobs", (route) => {
    workerApi.writes.push({
      path: "/api/v1/captioning/jobs",
      body: route.request().postDataJSON(),
    });
    return route.fulfill({
      status: 202,
      json: {
        id: "cap-1",
        folder: "studies",
        preset: "detailed",
        trigger: "",
        status: "running",
        stage: "witness",
        failure: null,
        total: 1,
        generated: 0,
        failed: 0,
        preview: [],
      },
    });
  });
  await page.route("**/api/v1/captioning/jobs/cap-1/images*", (route) =>
    route.fulfill({
      json: {
        job_id: "cap-1",
        filter: "latest",
        total: 0,
        limit: 30,
        offset: 0,
        items: [],
      },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/cap-1", (route) => {
    polled++;
    return route.fulfill({
      json: {
        id: "cap-1",
        folder: "studies",
        preset: "detailed",
        trigger: "",
        status: "complete",
        stage: "done",
        failure: null,
        total: 1,
        generated: 1,
        failed: 0,
        preview: [
          {
            name: entries[0].name,
            error: null,
            long: "golden hills",
            short: "hills",
            taggy: null,
          },
        ],
      },
    });
  });
  await page.route("**/api/v1/captioning/jobs/cap-1/apply", (route) => {
    workerApi.writes.push({
      path: "/api/v1/captioning/jobs/cap-1/apply",
      body: route.request().postDataJSON(),
    });
    return route.fulfill({ json: { written: 1, skipped: 0 } });
  });

  await page.goto("/datasets?tab=captions&dataset=studies");
  const first = page.locator(".virtual-grid textarea").first();
  await first.fill("manual edit");
  await page.getByRole("button", { name: "Auto-Caption", exact: true }).click();
  await expect(page).toHaveURL(/tab=autocaption/);
  await page.getByRole("button", { name: /Start Auto-Caption/ }).click();
  const apply = page.getByRole("button", { name: "Apply to Dataset" });
  await expect(apply).toBeVisible();
  expect(polled).toBeGreaterThanOrEqual(1);
  await expect(page.getByText("golden hills")).toBeVisible();

  await expect(apply).toBeDisabled();
  await expect(
    page.getByText("Save your manual caption edits before applying generated captions."),
  ).toBeVisible();

  await page.getByRole("button", { name: "Save manual edits" }).click();
  await expect(apply).toBeEnabled();
  await apply.click();
  await expect.poll(() => workerApi.writes.length).toBe(3);
  expect(workerApi.writes[2]).toEqual({
    path: "/api/v1/captioning/jobs/cap-1/apply",
    body: { variant: "long" },
  });
});

test("auto-caption stage trace auto-loads next page on scroll without clicking load more", async ({
  page,
}) => {
  const traceTotal = 75;
  const offsets: number[] = [];
  await page.route("**/api/v1/captioning/options*", (route) =>
    route.fulfill({
      json: { presets: [{ id: "detailed", label: "Detailed", variants: ["long"] }] },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/latest*", (route) =>
    route.fulfill({
      json: {
        job: {
          id: "cap-scroll",
          folder: "studies",
          preset: "detailed",
          trigger: "",
          status: "complete",
          stage: "done",
          failure: null,
          total: traceTotal,
          generated: traceTotal,
          failed: 0,
          preview: [],
        },
      },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/cap-scroll/images*", (route) => {
    const url = new URL(route.request().url());
    const offset = Number(url.searchParams.get("offset") ?? "0");
    const limit = Number(url.searchParams.get("limit") ?? "50");
    offsets.push(offset);
    const items = Array.from(
      { length: Math.max(0, Math.min(limit, traceTotal - offset)) },
      (_, idx) => {
        const n = offset + idx + 1;
        return {
          name: `frame_${String(n).padStart(5, "0")}.jpg`,
          evidence: [],
          draft: null,
          long: `caption number ${n}`,
          short: null,
          taggy: null,
          error: null,
        };
      },
    );
    return route.fulfill({
      json: { job_id: "cap-scroll", filter: "latest", total: traceTotal, limit, offset, items },
    });
  });

  await page.goto("/datasets?tab=autocaption&dataset=studies");
  const queue = page.getByRole("region", { name: "Trace image queue" });
  const list = queue.locator("ul");
  await expect(queue.getByText("50 / 75 loaded")).toBeVisible();
  await expect(queue.getByRole("button", { name: /Load .* more/ })).toHaveCount(0);

  await list.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });

  await expect(queue.getByText("75 / 75 loaded")).toBeVisible();
  await expect(queue.getByText("All loaded")).toBeVisible();
  await expect(queue.getByRole("button", { name: /frame_00075\.jpg/ })).toBeAttached();
  expect(offsets).toEqual([0, 50]);
});

test("interrupted auto-caption job offers one-click resume and completes cleanly", async ({
  page,
  workerApi,
}) => {
  await page.route("**/api/v1/captioning/options*", (route) =>
    route.fulfill({
      json: { presets: [{ id: "detailed", label: "Detailed", variants: ["long", "short"] }] },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/latest*", (route) =>
    route.fulfill({
      json: {
        job: {
          id: "cap-resume",
          folder: "studies",
          preset: "detailed",
          trigger: "studies",
          status: "interrupted",
          stage: "Witnesses 1–2",
          failure: "Caption server restarted",
          total: 2,
          generated: 1,
          failed: 0,
          completed: 1,
          written: 1,
          batch_size: 24,
          batch_index: 1,
          batch_count: 1,
          auto_apply_variant: "long",
          preview: [],
        },
      },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/cap-resume/images*", (route) =>
    route.fulfill({
      json: { job_id: "cap-resume", filter: "latest", total: 0, limit: 50, offset: 0, items: [] },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/cap-resume/resume", (route) => {
    workerApi.writes.push({
      path: "/api/v1/captioning/jobs/cap-resume/resume",
      body: route.request().postDataJSON(),
    });
    return route.fulfill({
      status: 202,
      json: {
        id: "cap-resume",
        folder: "studies",
        preset: "detailed",
        trigger: "studies",
        status: "complete",
        stage: "Format captions",
        failure: null,
        total: 2,
        generated: 2,
        failed: 0,
        completed: 2,
        written: 2,
        batch_size: 24,
        batch_index: 1,
        batch_count: 1,
        auto_apply_variant: "long",
        preview: [],
      },
    });
  });

  await page.goto("/datasets?tab=autocaption&dataset=studies");
  const resumeBtn = page.getByRole("button", { name: "Resume Job (1/2)" });
  await expect(resumeBtn).toBeVisible();
  await resumeBtn.click();

  await expect(page.getByText("Applied (2 .txt)")).toBeVisible();
  await expect(page.getByRole("button", { name: "Review Captions" })).toBeVisible();
  expect(workerApi.writes).toEqual([
    {
      path: "/api/v1/captioning/jobs/cap-resume/resume",
      body: { parallel_requests: 2, auto_apply_variant: "long" },
    },
  ]);
});

test("auto-caption keeps advanced options collapsed, avoids select truncation, and pins Cancel Job far right", async ({
  page,
  workerApi,
}) => {
  await page.route("**/api/v1/captioning/options*", (route) =>
    route.fulfill({
      json: {
        presets: [{ id: "detailed", label: "Detailed Dual Witness", variants: ["long", "short"] }],
      },
    }),
  );
  await page.route("**/api/v1/captioning/jobs/latest*", (route) =>
    route.fulfill({ json: { job: null } }),
  );
  await page.route("**/api/v1/captioning/jobs", (route) => {
    workerApi.writes.push({
      path: "/api/v1/captioning/jobs",
      body: route.request().postDataJSON(),
    });
    return route.fulfill({
      status: 202,
      json: {
        id: "cap-running",
        folder: "studies",
        preset: "detailed",
        trigger: "studies",
        status: "running",
        stage: "Witnesses 1–2",
        stage_index: 1,
        stage_count: 4,
        stage_done: 10,
        stage_total: 100,
        batch_size: 0,
        parallel_requests: 2,
        auto_apply_variant: null,
        failure: null,
        total: 100,
        generated: 10,
        failed: 0,
        written: 0,
        preview: [],
      },
    });
  });
  await page.route("**/api/v1/captioning/jobs/cap-running*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/images")) {
      return route.fulfill({
        json: {
          job_id: "cap-running",
          filter: "latest",
          total: 0,
          limit: 50,
          offset: 0,
          items: [],
        },
      });
    }
    return route.fulfill({
      json: {
        id: "cap-running",
        folder: "studies",
        preset: "detailed",
        trigger: "studies",
        status: "running",
        stage: "Witnesses 1–2",
        stage_index: 1,
        stage_count: 4,
        stage_done: 10,
        stage_total: 100,
        batch_size: 0,
        parallel_requests: 2,
        auto_apply_variant: null,
        failure: null,
        total: 100,
        generated: 10,
        failed: 0,
        written: 0,
        preview: [],
      },
    });
  });

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/datasets?tab=autocaption&dataset=studies");
  const optionsToggle = page.getByRole("button", { name: "Options" });
  await expect(optionsToggle).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByLabel("Pipeline mode")).toHaveCount(0);

  await optionsToggle.click();
  await expect(optionsToggle).toHaveAttribute("aria-expanded", "true");

  // Pipeline select must fit "Zero-swap (recommended)" cleanly even in compact + xlarge typography.
  await page.locator("html").evaluate((el) => {
    el.setAttribute("data-density", "compact");
    el.setAttribute("data-font-size", "xlarge");
  });
  const pipelineSelect = page.getByLabel("Pipeline mode");
  await expect(pipelineSelect).toBeVisible();
  const selectFit = await pipelineSelect.evaluate((el) => {
    const win = globalThis as unknown as {
      getComputedStyle: (node: unknown) => {
        fontWeight: string;
        fontSize: string;
        fontFamily: string;
        paddingLeft: string;
        paddingRight: string;
      };
      document: {
        createElement: (tag: string) => {
          getContext: (type: string) => {
            font: string;
            measureText: (s: string) => { width: number };
          };
        };
      };
    };
    const select = el as unknown as {
      clientWidth: number;
      selectedOptions: ArrayLike<{ textContent: string | null }>;
    };
    const text = select.selectedOptions[0]?.textContent ?? "";
    const style = win.getComputedStyle(select);
    const ctx = win.document.createElement("canvas").getContext("2d");
    ctx.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const needed =
      ctx.measureText(text).width +
      Number.parseFloat(style.paddingLeft) +
      Number.parseFloat(style.paddingRight);
    return { text, clientWidth: select.clientWidth, needed };
  });
  expect(selectFit.clientWidth, JSON.stringify(selectFit)).toBeGreaterThanOrEqual(selectFit.needed);

  await page.locator("html").evaluate((el) => {
    el.removeAttribute("data-density");
    el.removeAttribute("data-font-size");
  });
  await page.getByRole("button", { name: "Draft only" }).click();
  await page.getByRole("button", { name: /Start Auto-Caption/ }).click();

  expect(workerApi.writes[0]).toMatchObject({
    path: "/api/v1/captioning/jobs",
    body: {
      batch_size: 0,
      parallel_requests: 2,
      auto_apply_variant: null,
    },
  });

  // Running state collapses config dropdowns, replaces Use in run with Cancel Job, and pins it far right in the toolbar.
  await expect(page.getByLabel("Pipeline mode")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Use in run/ })).toHaveCount(0);
  const cancelBtn = page.getByRole("button", { name: "Cancel Job" });
  await expect(cancelBtn).toBeVisible();
  const toolbarBox = await cancelBtn.locator("xpath=ancestor::div[1]").boundingBox();
  const cancelBox = await cancelBtn.boundingBox();
  const viewport = page.viewportSize()!;
  expect(toolbarBox).not.toBeNull();
  expect(cancelBox).not.toBeNull();
  const rightGap = viewport.width - (cancelBox!.x + cancelBox!.width);
  expect(rightGap).toBeLessThanOrEqual(32);

  // Switching to Review keeps the single Cancel Job button in the toolbar without duplicating it in the banner.
  await page.getByRole("button", { name: "Review", exact: true }).click();
  await expect(page.getByRole("button", { name: /Cancel/ })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Cancel Job" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open Auto-Caption" })).toBeVisible();
});

test("image prep exposes detector/identity controls and tests face detection on one photo", async ({
  page,
  workerApi,
}) => {
  await page.route("**/api/prep/options*", (route) =>
    route.fulfill({
      json: {
        modes: ["Auto Prep (Face Crops)", "Resize Only"],
        megapixels: ["1.0"],
        faces: ["Largest Face", "Largest Male Face", "Largest Female Face"],
        face_tools: true,
        face_settings: {
          detector: "insightface",
          identity: "adaface",
          yolo_model: "",
          auto_threshold: 0.5,
          detectors: [
            ["insightface", "People (InsightFace)"],
            ["yolo", "Anime/drawn (YOLO)"],
          ],
          identities: [
            ["adaface", "People (AdaFace)"],
            ["dinov2", "Anime/drawn (DINOv2)"],
          ],
          finder: "InsightFace (people)",
          has_gender: true,
          insightface: true,
          local_model: "/models/fdetailer.onnx",
        },
      },
    }),
  );
  await page.route("**/api/prep/face_settings", (route) => {
    workerApi.writes.push({
      path: "/api/prep/face_settings",
      body: route.request().postDataJSON(),
    });
    return route.fulfill({
      json: {
        detector: "yolo",
        identity: "dinov2",
        yolo_model: "",
        auto_threshold: 0.5,
        detectors: [
          ["insightface", "People (InsightFace)"],
          ["yolo", "Anime/drawn (YOLO)"],
        ],
        identities: [
          ["adaface", "People (AdaFace)"],
          ["dinov2", "Anime/drawn (DINOv2)"],
        ],
        finder: "YOLO (anime)",
        has_gender: false,
        insightface: true,
        local_model: "/models/fdetailer.onnx",
      },
    });
  });
  await page.route("**/api/prep/test", (route) =>
    route.fulfill({
      json: {
        image:
          "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64'></svg>",
        finder: "YOLO (anime)",
        faces: [{ gender: "unknown", area: 4096, selected: true }],
      },
    }),
  );

  await page.goto("/datasets?tab=prep&dataset=studies");
  await page.getByLabel("Face Finder").selectOption("yolo");
  await expect.poll(() => workerApi.writes.length).toBe(1);
  expect(workerApi.writes[0]).toEqual({
    path: "/api/prep/face_settings",
    body: { detector: "yolo", identity: "dinov2" },
  });
  await expect(page.getByText(/switched to DINOv2/)).toBeVisible();
  await page.getByRole("button", { name: "Test Photo" }).click();
  await expect(page.getByText(/1 face\(s\) detected \(YOLO \(anime\)\)/)).toBeVisible();
});

test("caption studio shot balance panel filters framing buckets", async ({ page }) => {
  const shotBalanceItems = [
    {
      name: "close_01.jpg",
      path: `${folder}/close_01.jpg`,
      caption: "close-up portrait, front view, smiling",
    },
    {
      name: "full_01.jpg",
      path: `${folder}/full_01.jpg`,
      caption: "full-body shot, from behind, walking",
    },
  ];
  await page.route("**/api/v1/datasets/entries*", (route) =>
    route.fulfill({ json: { items: shotBalanceItems } }),
  );
  await page.route("**/api/captions*", (route) =>
    route.fulfill({ json: { items: shotBalanceItems } }),
  );
  await page.goto("/datasets?tab=captions&dataset=studies");
  await page.getByRole("button", { name: "Shot Balance" }).click();
  await expect(page.getByText("50% close-ups")).toBeVisible();
  await page.getByRole("button", { name: /Close-up \/ Portrait/ }).click();
  await expect(page.locator(".virtual-grid textarea")).toHaveCount(1);
  await expect(page.locator(".virtual-grid textarea").first()).toHaveValue(
    "close-up portrait, front view, smiling",
  );
});
