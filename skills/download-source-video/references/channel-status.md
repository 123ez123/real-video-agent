# Observed channel results — current local run

2026-11-12, Windows / Python 3.14.5 / yt-dlp 2026.10.26 / Node 24.15.0.
No login, exported cookies, certificate bypass, paid service, or publishing used.

| Channel | Current tested video assets | Outcome |
|---|---|---|
| X | NASA posts 1474724928360525827 and 2043428406407123203 | Both fully downloaded and decoded; 720p and 4K |
| YouTube | dRqHlta6lr8 and vMGuObY8_sw | Both fully downloaded and decoded; 1080p landscape and portrait |
| Bilibili | BV1gT421r7tP and BV19EZaYAEe9 | Both fully downloaded and decoded; 1080p |
| Official sites | Two NASA SVS deployment animations; two NVIDIA hosted clips | All four assets downloaded and decoded; 4K / 1080p |

11 live download attempts passed, 10 distinct file hashes: one NASA animation
was intentionally downloaded twice to test reverse processing and duplicate counting.
Successful batches were resumed with file hashes rechecked and no downloads.
The old failing YouTube and Bilibili URLs both succeeded here. The old failures'
root causes remain undetermined; this does not prove that authentication fixed them.

Full records: `evidence/audit-final/records.json`. Raw logs and media remain local
under `outputs/`. The initial five attempts use the original record schema; later
attempts also retain explicit full-decode logs. A deliberately truncated local
fixture was rejected as `file_corruption`; it is not a live download success.

CGTN's clip includes a labeled AI avatar and animation. NASA SVS clips are
animations. X/YouTube Webb clips depict the same underlying event. Platform count
and file hashes are not measures of independent evidence or unique visual coverage.

## Earlier cloud results (historical, not the current environment)

Reported before handoff on 2026-11-12; outcomes are environment- and video-specific.

- X: one public NASA video downloaded and fully decoded without user cookies (212.52 seconds, 1280×720).
- Official sites: NVIDIA download fully decoded; three distinct OpenAI demonstration clips passed batch download and decode.
- YouTube: NASA metadata parsed; actual media endpoints returned 195-byte HTML “Site Unavailable”, not video. Not working end to end in this environment.
- Bilibili: one public 41-second video metadata parsed; both media transfers returned HTTP 567. No playable file obtained.

These tests do not grant redistribution permission, guarantee all URLs work, or constitute scene authenticity review. Original videos, signed media URLs, raw extraction metadata and private logs are not included.
