# Round 2 — watch, understand, return to the argument

> 后续勘误：本版把 Riley 原帖 It graded it 误归为作者手工操作，仅保留历史对照。最终修复见 round-04。

Accepted output: 70.933333 s. SHA-256 `0ed42d610173e84b1d19f729a8b087551c97b28b5592ae2196b26993d1db1faa`.

The narration now gives a concrete observation before each original passage: watch daylight become night, then watch the wireframe reveal return to materials. The first return acknowledges what was seen before explaining the author's post-production. The ending stays with two reviewed finished-scene views instead of returning to a prompt screen.

Generic matching now supports reviewed scene preferences, same-sentence continuity and avoidance of subsecond tails. Semantic detail requirements, hash binding, reserved original-sound ranges, source budgets and no reuse remain hard constraints. A real short-tail allocation defect was reproduced and fixed with bounded lookahead. A longer Riley paragraph exceeded the unchanged 24 s source budget; the paragraph was tightened instead of expanding the budget or looping footage.

Compared with R1, source-continuous content runs are 26 → 24; runs under 1 s are 3 → 0; median run 2.17 → 2.77 s. Render jobs 34 → 25 is an encoding fact, not itself a visual improvement. Same-asset source jumps are 15 → 17, including purposeful transitions around original passages: not every count decreased. The accepted gains are clearer observation/return, no subsecond fragments, and the coherent ending.

Both original passages remain unchanged at 12.1 s total; four unique media files, zero source-interval reuse, no global speech speedup, full decode and screenshot-motion checks pass. Related matching/timeline/rhythm regression: 133 tests passed. Subjective audio listening remains unverified. Existing source bytes were rechecked, not newly downloaded.

> 后续勘误（R4复审发现）：本版将 Riley 原帖 It graded it 错译成作者自己调色/加标题。原文实际是作者对模型工作流的报告。本版仅保留历史对照，不作为最终事实验收版本；修正版见 round-04。
