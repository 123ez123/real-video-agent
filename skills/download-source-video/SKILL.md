---
name: download-source-video
description: Download authentic source videos from X, YouTube, or official and community pages, verify playable files and record provenance. Use for source acquisition and channel diagnostics, not editing or publishing.
---

# Source video acquisition

## Current local implementation (2026-11-12)

Windows / Python 3.14 / Node 24 has now been tested. Read `references/channel-status.md`
for the distinction between current local evidence and the earlier cloud results.
Records and manifests use explicit UTF-8. `--title`, `--rights-note`, and
`--footage-type` retain candidate annotations separately from extractor metadata.
Full verification records ffprobe output, all video/audio decode logs, hashes,
and failure stage/category. Metadata duration and file duration are compared
(tolerance: max of 2 seconds or 2%; a mismatch blocks success).
`--download-timeout` defaults to 600 seconds for the yt-dlp transfer subprocess.

`download-plan` splits an already-reviewed candidate list into 1–10-item manifests
and records exact URL/page duplicates. It does not search or automatically execute
all batches. `download-report` aggregates batches and rechecks hashes without
exporting signed download URLs or private extraction logs. An optional
`--reviews` file applies explicit provenance corrections without changing attempts.
Treat one batch directory as single-writer; do not run concurrent writers on it.

Deliver actual playable files, not just URLs or page screenshots. A successful download is not proof that footage shows the requested event, that the uploader owns it, or that reuse is licensed.

## Route

1. Read the original page with available search or browser tools. Record original page URL, observed author/account, title, and intended relevance. Prefer the original official account over reposts. Keep allegations and generated demonstrations distinct from recorded events.
2. Check the current environment and existing tools. Use `scripts/acquire.py` with an existing Python environment containing the official `yt-dlp[default]` package and system ffmpeg/ffprobe. For current YouTube extraction, the helper uses an existing supported Node runtime when available (tested with Node 24); missing JavaScript support is a tooling error, not proof that the video is unavailable. If missing, use a permitted isolated install from the official PyPI package; do not silently install system-wide or claim an install passed before checking.
3. For X/YouTube use the original post/watch URL in `--url`. For a direct file use `--direct`, with a media URL actually observed on that page. Do not guess CDN paths. Exact URL may expire; recover it from the original page, not from an old cache.
4. If ordinary download fails, inspect the current error. A supported browser download is a separate permitted route when available. Reuse a signed-in browser only within the user's task and authorization. Do not export cookies, extract tokens, spoof identity, rotate proxies, bypass DRM/paywalls/access controls, or use unknown third-party parsing sites. A CAPTCHA or login requires the applicable user flow. Respect denied/canceled operations; do not relabel them as generic networking failures.
5. Successful files require nonzero video dimensions/duration, full decode without errors, a SHA-256 hash, and a provenance record. Review sampled frames separately for semantic suitability. Neither ffprobe nor ASR authenticates the scene.
6. Report each channel independently: succeeded and verified / downloaded but verification failed / login required / access denied / canceled / transport error / unavailable tools / not tested. Do not say a platform works from a page opening, or does not work from one canceled attempt.

## Invocation

```sh
python scripts/acquire.py --url ORIGINAL_OR_OBSERVED_MEDIA_URL \
  --page ORIGINAL_PAGE_URL --author OBSERVED_ACCOUNT \
  --out ISOLATED_OUTPUT_DIRECTORY [--direct] [--max-bytes 524288000]
```

The script has no cookie/proxy/security-bypass options, disables ambient yt-dlp configuration, restricts one URL rather than playlists, and records attempts before downloading. Do not alter these controls just to overcome a refusal. Every attempt requires a new empty output directory; never reuse one for a different URL. Existing-file validation does not itself prove download provenance; retain the browser download result alongside it. For browser-downloaded files use `--verify-file PATH` with the same page/author fields. A download may remain pending even after the browser button succeeds; inspect the resulting bytes before reporting completion.

## Evidence and test status

`references/channel-status.md` summarizes dated live test outcomes, not evergreen platform guarantees. Preserve failures along with successes. Mark content review and reuse permission separately. Keep private/signed CDN URLs and credentials out of user-facing reports. Only proceed to editing after the user's requested download checkpoint is satisfied.

A still-pending attempt after a terminated process has an unknown outcome: inspect it before any retry. Generic downloader errors retain the exact diagnostic; classify login, denial, cancellation, or transport failure only when the evidence supports that classification.

URL checks reject HTTP downgrades, embedded credentials, nonstandard ports, localhost names and literal non-public IPs, including direct-download redirects. They do not provide DNS-rebinding protection or replace the execution environment network controls. Use only observed original-source URLs, not arbitrary user-submitted fetch endpoints.

## Bounded batches

For multiple already-reviewed candidates, use `scripts/batch.py manifest.json --out NEW_DIRECTORY` in the same Python environment. Manifest is an array of 1–10 objects with `url`, `page`, `author`, and optional `direct: true`. It runs sequentially, creates separate immutable attempt directories, preserves each error and a running summary, and does not retry failures automatically. `--reverse` changes the explicit manifest order. `--resume` accepts an existing batch only with its identical manifest, rechecks successful file hashes, and downloads only never-started items; failed/canceled/uncertain attempts remain blocked rather than being retried. Stop batch execution if a restriction applies to remaining items as well. Duplicate hashes mean duplicate bytes, not additional unique footage.

The runner now stops later requests to the same host after an authentication,
access-restriction, or DRM result; a recorded cancellation stops later items.
Parent interruption records `canceled` and preserves the previous completed summary.
Review the interrupted attempt before any retry. Before starting another batch,
carry forward unresolved restrictions; there is no global cross-batch scheduler.

In this managed environment, the downloader uses the existing system certificate trust store (`no-certifi`) rather than the separately bundled certifi store. HTTPS validation remains enabled; never use `--no-check-certificates`, add an untrusted CA, or alter system trust to make a download work. Preserve TLS errors in the attempt log.

## Discovery, quality, and resumption

Run `scripts/check_dependencies.py` before diagnosing missing-tool failures. Standard downloads perform metadata preflight; use `--inspect-only` to inspect without downloading. Default is best available quality, not a hidden 720p cap. Use `--max-height` only when that cap is intended, and report the selected and actual resolution. Size limits stop rather than downgrade. Read [methodology-integration.md](references/methodology-integration.md) for incorporated user methodology, exact resume semantics, unimplemented Windows/Drive/playlist routes, and the remaining YouTube limit.


## Explicit reviewed X media selection (2026-11-13)

A post can include both its own video and a quoted post's video. The extractor may
return multiple entries; the workflow still does not automatically expand them.
After reading the original and inspecting the entry identities, an explicit X
`/video/1` URL may select the reviewed item while `page` remains the original post.
Set `expected_media_id` in the batch manifest (CLI `--expected-media-id`). Both
preflight and downloaded info IDs must match; otherwise preserve the attempt as
`source_identity_mismatch`. Resume and episode inventory check this identity too.
Do not infer creator identity from the playlist uploader: quoted entries may carry
the parent author's label. This option cannot validate direct or existing-file routes.
