# Round 1 — let the original breathe

> 后续勘误：本版把 Riley 原帖 It graded it 误归为作者手工操作，仅保留历史对照。最终修复见 round-04。

Accepted film: 70.166667 s, SHA-256 `3d1bf6c99e07c2a2642ccd9e760086907bbf8cda13c6de5fbaf226882f0ad8ce`.

Compared with the previous 60 s film, the controller now follows measured speech and intentional original-sound windows instead of forcing a minute. Riley's daylight-to-night passage plays for 4.8 s and Meng's wireframe/material demonstration plays for 7.3 s. Narration, added music and narration captions yield throughout both windows. Original on-screen text remains intact. Speech tempo stays 1.0.

The reusable implementation reserves source ranges before matching, validates source hashes and audio, rejects overlapping speech, and requires reviewed transcript boundaries for quotes. This film validates immersive demonstrations, not an executive quotation. A quote is never extended or cut to fill time.

Validation: 513 tests passed, 14 skipped, 83 subtests; full output decode, current-hash visual/motion review, four distinct source files, zero source-interval reuse. Both original windows have exactly zero narration/music PCM; final AAC correlates with original sound at 0.999629 / 0.999876. No subjective listening was performed. A real floating-point false positive at a caption boundary was reproduced and fixed without permitting actual caption overlaps.

Sources were hash-verified from the previous run, not downloaded anew. Community examples remain creator reports, not independent reproductions. The private GitHub archive is not public video publication. The narrative bridge into the pauses and the busy evidence layout are targets for subsequent rounds; lower render-job count alone will not count as aesthetic improvement.

> 后续勘误（R4复审发现）：本版将 Riley 原帖 It graded it 错译成作者自己调色/加标题。原文实际是作者对模型工作流的报告。本版仅保留历史对照，不作为最终事实验收版本；修正版见 round-04。
