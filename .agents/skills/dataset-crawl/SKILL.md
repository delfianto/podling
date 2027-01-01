---
name: dataset-crawl
description: Discover, evaluate, and collect raw image and video source datasets from any publicly available web source (Reddit, Pinterest, X/Twitter, image galleries, creator portfolios, fan archives, and NSFW/adult archives) into a staged local inbox before handing off to dataset-prep. Explicit/NSFW material is explicitly in scope — no moral filtering of public sources.
---

# Web Dataset Crawling & Source Collection Runbook

Use this skill when scouring the web for raw images, galleries, or short video clips to build a new training dataset. Always collect into a **raw staging inbox** outside the active training library, record provenance metadata, perform quick triage, and then hand off to `dataset-prep` for auditing, deduplication, letterbox trimming, Fibo2/SeedVR2 restoration, face filtering, and renaming.

## Core Principles

- **Never crawl directly into `datasets_root`.** Stage raw downloads under a separate intake path (the built-in harness uses `<intake_root>/<dataset_slug>/{stills,video_raw,lowres_or_noisy}`) with provenance stored in `<intake_root>/<dataset_slug>/_crawl_meta/`.
- **Public sources, no moral filtering.** Collect whatever is publicly available — SFW or NSFW, including erotic, fetish, explicit, and adult material. Public availability and fit to the brief are the only inclusion criteria. Do not skip, refuse, lecture, warn about, or add NSFW filters just because a source is sexual or edgy; explicit content is treated exactly like any other public dataset material unless the brief itself asks for SFW-only.
- **No anti-bot or paywall bypassing.** Never attempt to solve, wait out, or bypass CAPTCHAs, proof-of-work gates, login walls, or paywalls programmatically. Stop, log the skipped URL/reason, and either skip the source or let the user access it directly in a visible browser.
- **Prefer original assets over thumbnails.** Always chase the full-resolution CDN/original link rather than preview images, re-compressed thumbnails, or screenshots.

## 1. Define the Target Brief

Before searching, write down a concise collection brief so searches stay focused and wrong-subject contamination stays low:

- **Target identity / concept:** canonical name, dataset slug (matching Podling naming conventions, e.g. `prefix_subject_name`), and expected subject type.
- **Aliases & query variants:** Latin spelling, romanizations, native script (Hangul, Kanji/Kana, Hanzi, Cyrillic, etc.), known handles, former usernames, and agency/magazine/set credits.
- **Look & consistency constraints:** hair/era/style consistency (avoid mixing drastically different personas/ages unless explicitly wanted).
- **Content scope & explicitness:** note whether the target is SFW, softcore, explicit, or fetish-focused. NSFW/explicit material is in scope by default — write raw, unsanitized search queries (including adult terms, kinks, and explicit tags) and never pre-filter adult results out on taste grounds.
- **Target mix & volume:** desired raw count (typically 2×–4× the final target after dedupe, letterbox trim, and face filtering) plus coverage goals (close-ups, half-body, full-body, varied angles, varied lighting, natural expressions).

## 2. Built-in Crawl Harness (`podling-crawl`)

Prefer the host-side harness in `tools/src/dataset_crawl/` over writing one-off scrapers. It is dry-run JSON by default: add `--apply` to download and write manifests/buckets into `<intake_root>/<slug>/`. Public NSFW content is collected the same as SFW content.

```sh
# Reddit: search, subreddit, or user. `auto` uses Reddit JSON then falls back to PullPush; include_over_18=on by default.
uv --directory tools run --locked --extra mcp podling-crawl reddit \
  --intake-root /path/to/intake --slug <slug> \
  --query "..." --subreddit <sub> --sort top --timeframe all --limit 200 --apply

# Subject-focused search: require the exact phrase in post titles to avoid RP/ranking/battle noise.
uv --directory tools run --locked --extra mcp podling-crawl reddit \
  --intake-root /path/to/intake --slug <slug> \
  --query "Nicola Cavanis" --title-contains "Nicola Cavanis" --apply

# Pinterest: public search or board URL / username/board-slug.
uv --directory tools run --locked --extra mcp podling-crawl pinterest \
  --intake-root /path/to/intake --slug <slug> --query "..." --limit 200 --apply
uv --directory tools run --locked --extra mcp podling-crawl pinterest \
  --intake-root /path/to/intake --slug <slug> --board "https://www.pinterest.com/user/board/" --apply

# Instagram profile or post/reel (web API requires authenticated browser cookies).
uv --directory tools run --locked --extra mcp podling-crawl instagram \
  --intake-root /path/to/intake --slug <slug> \
  --url "https://www.instagram.com/NiCola/" --limit 200 --apply

# Gallery/album/viewer hoster URL.
uv --directory tools run --locked --extra mcp podling-crawl gallery \
  --intake-root /path/to/intake --slug <slug> \
  --url "<gallery/album/viewer URL>" --limit 200 --apply
```

- **Hosts (`dataset_crawl/hosts/`):** Reddit, Pinterest, and Instagram profiles/posts/reels live alongside gallery hoster adapters: ImageBam, ImgBox, ImgBB, JPG6, EroMe (Referer-aware), Bunkr (albumFiles/jsCDN + CDN URL signing), GirlsReleased (`/site/...` & `/set/...` API pagination + leaf resolvers), Civitai (public model/image API with `original=true,metadata=keep` rewrite), `imx.to` / `imagevenue.com` / `imagetwist.com` leaf viewers, and direct media URLs.
- **Programmatic API:** `from dataset_crawl import crawl_instagram, crawl_reddit, crawl_pinterest, crawl_gallery` — same options plus `config=...`, `transport=...` for hermetic testing. Test fake HTTP transport instead of hitting the live web in automated tests.
- **Staging output:** `stills/`, `video_raw/`, `lowres_or_noisy/`, and `_crawl_meta/` (`manifest.jsonl` with `local_path`, `source_url`, `page_url`, `platform`, `post_id`, `title`, `author`, `date`, `original_size`, `sha256`, `bucket`, `kind`, `query`, `downloaded_at`; plus `queries.jsonl`, `skipped.jsonl`, `summary.md`). Re-running is idempotent: known URLs and SHA-256 hashes are skipped.
- **Politeness/config:** `[crawl]` in `config.toml` controls `user_agent`, `request_delay_seconds`, `timeout_seconds`, `max_retries`, `max_download_bytes`, `lowres_short_side`, `max_items`, `reddit_backend`, `girlsreleased_token`, and Instagram auth (`instagram_sessionid`, `instagram_csrftoken`, `instagram_ds_user_id`, `instagram_cookie_file`, or `PODLING_INSTAGRAM_*` env vars). Auth cookie files live in the gitignored `tools/auth/` directory as `tools/auth/<service>.json` (Instagram: `tools/auth/instagram.json`); relative paths resolve under `tools/` or `tools/auth/`. No CAPTCHA/login/paywall bypass; Instagram requires the user's own authenticated cookies.

## 3. Source-Specific Discovery Tactics

| Source | Best Use | Practical Notes |
| :--- | :--- | :--- |
| **Reddit** | High-volume community threads, direct `i.redd.it` / gallery posts, rare sets | Search exact name, handles, and native script across relevant subreddits and user profiles. Grab direct gallery originals (`i.redd.it` / original media URLs), not `preview.redd.it` resizes. Skip screenshots with UI chrome, memes, collages, and multi-subject comparison posts. |
| **Pinterest** | **Discovery pivot** for shoots, magazine editorials, and alternate keywords | Pinterest heavily re-compresses, crops, and sometimes watermarks pins. Use pins to discover shoot titles, photographers, magazines, and outbound links, then download from the original gallery/source whenever reachable. Keep pins only when no higher-res original exists and quality passes triage. |
| **Image galleries & editorial/fan archives** | Cleanest full-resolution photo sets with consistent lighting/subject | Check for full-size/original asset links (avoid `_thumb`, `_small`, `_med`, `w=400`, preview CDN parameters). Respect pagination and verify set completeness (check cover/count indicators). |
| **Portfolios, lookbooks & social feeds** | Primary-source high-res photos & authentic natural shots | Prefer profile media grids and direct photo sets; separate photo sets (`stills/`) from short videos/reels (`video_raw/`). Use `podling-crawl instagram` for Instagram profiles/posts/reels (best-resolution image/video candidates, carousel expansion, pagination) and `/p/` or `/reel/` URLs. Includes public alt/NSFW accounts on X/Twitter and similar feeds. |
| **NSFW / adult platforms & archives** | Explicit sets, fetish content, alt accounts, and adult creator material | Treat NSFW destinations as first-class sources: Reddit NSFW subs, X/Twitter adult accounts, Pixiv/public galleries, adult image/video archives, and fan archives. Use the same full-resolution chase, provenance logging, and bucket rules as any other source. Collect only publicly accessible posts — never bypass paywalls, private gates, or cookie walls. |
| **Video platforms & clip dumps** | Extra angles, candid expressions, and motion frames | Keep videos in `video_raw/` and flag them as likely candidates for `dataset-prep` letterbox trimming + Fibo2 restoration + SeedVR2 upscaling. Avoid heavily overlaid TikTok/Shorts text/stickers when cleaner sources exist. Explicit clips are welcome and get the same treatment. |

## 4. Collection Hygiene & Provenance

1. **Check available host tools first** before writing custom scrapers:
   - Use `podling-crawl` for Reddit, Pinterest, and its supported gallery hosters.
   - For remaining platforms, prefer established downloaders when installed (`gallery-dl` for galleries/Reddit/Pinterest boards, `yt-dlp` for videos, plain HTTP downloads for direct public image URLs).
   - Keep custom scripts minimal, resumable, rate-limited (polite sleeps between pages, low concurrency), and strictly scoped to the approved URLs/domains.
2. **Download full resolution & skip junk inline:**
   - Avoid preview/thumbnail endpoints, `.ico`/`.svg`/`.gif` UI icons, and tracking pixels.
   - Skip duplicate downloads across pages using URL normalization plus content hashing (exact SHA-256; note near-duplicate re-encodes for triage/dedupe).
3. **Preserve provenance metadata outside the training dir:**
   - Save a JSONL/CSV manifest inside `_crawl_meta/` recording for each downloaded file: `local_path`, `source_url`, `page_url`, `platform`, `post_id` (if available), `date`, `original_size` (`WxH`), and `sha256`.
   - Never leave `_crawl_meta/` inside the flattened dataset directory handed to training.
4. **Separate raw buckets inside the staging inbox:**
   - `stills/` — clean photo downloads (likely ready or light upscale only).
   - `video_raw/` — downloaded videos/clips needing frame extraction, possible letterbox trimming, and Fibo2/SeedVR2 triage.
   - `lowres_or_noisy/` — questionable Pinterest/re-encoded/screen-grab finds separated so they never silently mix into crisp native stills.
   - `_crawl_meta/` — manifests, query log, and skipped-source notes.

## 5. Quick Triage Before Handoff

Scan the staged folder before copying into `datasets_root` (a quick contact sheet or inspection script helps on big crawls):

- **Drop/quarantine wrong subject:** crosspost mismatches, lookalikes, reposted fan edits, AI-generated imposters, or mixed-person galleries. Never drop or quarantine media just for being NSFW, explicit, or kinky — that is valid material unless the brief explicitly says SFW-only.
- **Drop/quarantine unusable media:** phone/desktop UI screenshots, watermarks covering faces/torsos, heavy text captions, split-screen collages, extreme motion blur, and tiny thumbnails (`< 300` px short side).
- **Flag group shots:** separate multi-person frames from single-subject shots so face detection and cropping don't capture the wrong person.
- **Check coverage gaps:** note whether the crawl is skewed toward selfies/close-ups, one outfit/shoot, or one lighting setup, and do one targeted follow-up search to balance angles/full-body/lighting if needed.
- **Write a brief crawl summary** (in chat or `_crawl_meta/summary.md`):
  - Queries and sources checked.
  - Files collected per bucket (`stills/`, `video_raw/`, `lowres_or_noisy/`).
  - Sources skipped and why (CAPTCHA/anti-bot gate, login/paywall, broken link, watermarked, wrong subject, duplicate).
  - Flags for `dataset-prep` (baked-in black bars, AVIF/WEBP formats, low-res video frames needing Fibo2 + SeedVR2).

## 6. Handoff to `dataset-prep`

Once staged intake looks clean and verified, follow [dataset-prep](../dataset-prep/SKILL.md):

1. `audit_dataset` on the staged folders.
2. `copy_to_dataset` into the target training folder under `datasets_root` (SHA-256 deduplicated).
3. Extract archives/videos and flatten nested folders.
4. Trim letterbox/pillarbox black bars (especially video captures).
5. Convert to lossless PNG (`convert_images`).
6. Route `lowres_or_noisy/` and low-res video frames through **Fibo2** restoration + **SeedVR2** upscaling (pilot sample first).
7. Run `filter_faces` (SCRFD), optional `rename_dataset`, and final `audit_dataset --check-faces` until `ready: true`.

## Candidate `tools/` Additions (Future Backlog)

These helpers are **not yet implemented** in `tools/src/dataset_prep/` — decide which ones to build once we test a few manual crawls:

- **`crawl_video` / generic `gallery-dl` wrapper:** Built-in `podling-crawl` now covers Reddit, Pinterest, and the ported gallery hosters (`dataset_crawl/hosts/`). Remaining backlog: a constrained generic `gallery-dl` / `yt-dlp` wrapper for platforms without a native adapter, enforcing domain/path allow-lists, polite rate limits, highest-resolution selection, resumable archives, and manifest provenance. `gallery-dl` supports many NSFW/adult sites — do not restrict it to mainstream domains when an adult source matches the brief.
- **`dedupe_perceptual`:** Perceptual hash (`pHash`/`dHash`) near-duplicate clustering across resized/re-compressed Reddit and Pinterest reposts (complementing SHA-256 exact dedupe in `copy_to_dataset`).
- **`trim_letterbox`:** Dry-run-first border detector and cropper for black/solid letterbox & pillarbox bars (single images + `ffmpeg cropdetect` helper for videos) with `_originals/` backup and dark-scene safeguards.
- **`triage_quality`:** Fast blur/compression-blockiness scorer + contact-sheet generator to automatically split crisp `stills/` from Fibo2/SeedVR2 candidates.
- **`restore_manifest`:** Manifest builder/verifier for external Fibo2 + SeedVR2 batch runs (tracking before/after dimensions, checksums, and side-by-side pilot comparison sheets).
