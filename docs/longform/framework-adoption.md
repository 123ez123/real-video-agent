# Longform framework adoption

## Decision

Use the external kit as a source of workflow ideas only. Keep this repository's
implementation independent and focused on evidence-based, real-footage films.
The current measured suite baseline is **751 passed, 14 skipped, 83 subtests
passed**. This does not certify a three-minute film: that deliverable is still
unfinished.

## Different starting material

The kit assumes the user supplies a finished narration and treats its measured
audio as the spine of the production. This project starts from user keywords,
then gathers verifiable sources and clips, writes a narration, and creates a
voice track. Existing clause timing already follows the rendered narration and
preserves original-audio windows; retain that clock rather than importing a
second audio workflow. A supplied narration can inform a future mode, but it is
not the current default contract.

## Keep and adapt

- Add explicit chapter intent to the brief. Each chapter answers a distinct
  question and hands the viewer to the next; beats identify their chapter.
- Have one host Agent own the full argument, evidence map, narration, and
  consistency across chapters. Production can be divided internally, but each
  section must meet its source and narration requirements before it joins the
  film.
- Keep the independent final review. It should inspect the assembled film,
  compare claims with bound evidence, and issue concrete repair items.
- Preserve resumable project state and evidence hashes so interrupted work can
  continue without silently changing inputs.
- Reuse the existing render cache only when its signature matches the current
  command, media inputs, and renderer identity. A cached render is not approval.

## Do not import as rules

- **Remotion:** the external kit uses it as its authored graphics engine. This
  project assembles real footage, source screenshots, narration, and captions
  with its existing FFmpeg pipeline and audits; adopting Remotion would add a
  second renderer without improving the current source-evidence contract.
- **One final render only:** not suitable here. A failed technical or visual
  review must create a repair task and a new render. Retain failed artifacts
  and require the latest output hash at review.
- **Mandatory user approval gates:** the user has authorized self-review and
  private GitHub archival for this work, not public publication. Follow that authorization; do not block each pilot or
  stage for a new approval. Record that authorization and still require the
  evidence-based final review.
- **Bundling the external kit:** the user confirmed their membership allows
  distribution. This work remains an independent implementation; do not copy,
  package, or redistribute the original kit or its text.

## Current boundary

The immediate target is a three-minute film. The repository has chapter
planning and cache primitives, but the current three-minute production is not
complete. An eight-minute workflow has not been implemented or validated; do
not claim support for it based on the external package.
