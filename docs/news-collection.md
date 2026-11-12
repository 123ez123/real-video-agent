# Collector and reusable media extractor

Implemented in `real_video_agent/news_collection.py`. Task was reprioritized before live smoke testing. No live discovery or media downloads are claimed here; existing video/assets were not changed.

## Reusable footage workflow

- `extract_media(html, source_url)` returns source-bound candidates from img/video/source, srcset, OpenGraph and JSON-LD. Relative/protocol-relative URLs resolve to HTTPS. Likely logos/tracking/newsletter/banner images are excluded. Scores are heuristics, not semantic matching. Rights remain `unknown`.
- `download_approved(entry, review, directory)` requires exact `digest(entry)` in `review.entry_sha256`, matching `url` and `source_url`, `editorial_approved: true`, nonempty `reviewer`, and `scope: download-local-preview`. This review is a local audit gate, not proof of legal rights or permission to publish.
- Downloads use existing `core.fetch` public-HTTPS/private-address checks and redirect validation. Default limit 20 MB, hard cap 50 MB. Magic bytes plus Pillow image verification or ffprobe video verification are required; minimum 160×90, maximum 40 megapixels, maximum video duration 600 s. HTML/SVG/playlists are rejected. Output is content-addressed and includes SHA-256, dimensions, provenance, review, and `publication_authorized: false`.
- Pillow and ffprobe must be installed for the corresponding validation. Tests use mocked fetch and generated PNG bytes, not network footage.
- JS-only embedded players, HLS playlists, YouTube/Vimeo downloads, caption-based matching, human visual inspection, and copyright clearance are not implemented. Candidate discovery does not establish relevance, ownership, or reuse permission.

## Collector API (not live validated)

`collect(sources, now=aware_datetime, max_age_days=1, max_articles=20)` accepts explicit official URL specs with `mode` (`feed`, `home`, `article`) and optional exact `allowed_hosts`. No current article URLs are embedded. RSS/Atom publication fields and article publication metadata/JSON-LD provide dates; modification/retrieval dates do not count. Undated, conflicting, stale and future candidates cannot enter accepted articles. Date-only sources explicitly carry day precision. Home mode follows bounded same-allowlist links and can miss articles behind navigation limits. A one-day window is rolling for timestamp sources, calendar-day inclusive for date-only sources, not necessarily “today in the user's timezone.”

CLI: `python -m real_video_agent.news_collection sources.json --output report.json --max-age-days 1 --max-articles 20`

Access failures are explicit report errors. No access-denial bypass is implemented. `core.fetch` performs DNS checks before requests but does not pin connections to validated IPs; strong adversarial DNS-rebinding protection is not claimed.

## Verification

`python -m unittest discover -s tests -p test_news_collection.py -v`: 9 tests passed. Covers extraction, source binding, URL resolution, date validation, stale/future/conflict rejection, feed/home modes, host boundaries, explicit access failure, approval mismatch rejection, magic rejection, and verified PNG download. No live smoke run completed because the owner changed priority to reference-audio footage montage.
