# Integration of the supplied media-downloader methodology

Source: user-supplied downloader methodology reviewed and adapted for this Linux implementation. Supplied PowerShell scripts were not executed.

## Applied to the current Linux implementation

- Discovery, transfer, post-processing and verification are distinct stages.
- `check_dependencies.py` reports actual versions/availability without installing anything.
- Standard extraction first inspects metadata; `--inspect-only` stops with `metadata_inspected_not_downloaded`, never download success.
- Default quality is best available video/audio (`bv*+ba/b`). Optional `--max-height` is an explicit cap and has no unlimited fallback. Record the choice and actual result. A byte cap may block a download; it does not silently downgrade quality.
- Full decode, stream dimensions, duration, bytes, hash and residual `.part`/`.ytdl`/unmerged-stream checks are required. Exit status alone is insufficient.
- A bounded manifest preserves ordering; `--reverse` explicitly reverses it.
- `batch.py --resume` requires the identical manifest and order, and skips only files whose prior success record and current hash agree. Missing, modified, canceled, failed and uncertain attempts remain visible and are not silently retried. Each run appends an audit record.
- Original-source pages, authors, extracted metadata and evidence remain associated with each file; generated demonstrations are not called independent tests.

## Deliberately not auto-enabled

- No proxy swapping, forced network routes, cookie extraction or certificate-check suppression. The attachment does not authorize evasion of current access limits.
- Deno/aria2 are optional implementation choices, not mandatory installs. Current Node 24 plus official yt-dlp-ejs handles supported JavaScript extraction. aria2 cannot be assumed to fix an access-denied HTML response.
- No implicit playlist expansion: inspect the scope, then form an explicitly reviewed bounded manifest. The current helper does not download entire playlists from a single link.
- Byte-level partial-transfer resumption is not yet implemented; batch-level verified resume is implemented. Do not equate them.
- Drive folder recursion, gdown, Bilibili premium formats and Windows WinGet/PowerShell execution were not implemented or tested in this environment. For requested Drive tasks, use authorized connected Drive tools and the corresponding skill. Account login or premium content needs appropriate user authorization and access.
- No fallback to format 18 solely to defeat an access problem. Discuss quality changes when relevant, and do not use format changes to bypass a restriction.

## Remaining YouTube limitation

On the tested NASA YouTube page, metadata and formats are accessible, but media requests returned 195-byte HTML `Site Unavailable / Unable to access this site`. The integrated workflow must retain this as a failed media transfer. The methodology does not itself remove that restriction.
