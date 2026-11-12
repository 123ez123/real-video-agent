# Round 4 — clear judgment, factual repair and verified motion

Final film: **72.0 s**, 1920×1080 at 30 fps; SHA-256 `6ecdbfac06b9ec724b67d2f6990f069bda0c3304516148538422956731adaf7f`.

The conclusion now names three concrete criteria—story, continuity and detail—while the last real camera movement continues for about one second after speech. Two setup fragments were replaced by longer reviewed moments, and the flower-world exit now returns forward in source time. All 12.1 seconds of the original-sound passages remain intact, with narration, added music and narration captions yielding. Global narration tempo stays 1.0; source video is not accelerated.

## Rejected attempts were real

1. Independent original-post review caught a factual mistake inherited from R1–R3: Riley wrote “It graded it…” about the model workflow, not that the creator manually graded and added titles. Research, narration and screenshot summary were corrected. The source remains a creator report, not independent proof of execution. `claim_attribution` now binds original pixels, the reviewed source statement, actor, scope and current narration/summary; a change invalidates the old review. Code does not automatically understand pronouns.
2. The revised speech shifted a screenshot cut onto a visible edge discontinuity. Exact PNG review rejected frame 919 despite a passing whole-image mean. A nonzero source start timestamp after seeking advanced the screenshot frame clock. Resetting PTS after frame-rate conversion fixed the phase mismatch; real 24/30/29.97 fps integration tests reproduce the old defect and verify the fix.
3. A second edge check at frame 1117 rejected a later render. Lossless/reference comparison isolated additional damage from encoding every segment with CRF19 and then encoding the full movie again. Intermediate H.264 is now lossless, followed by one delivery encode. Screenshot supersampling was also refined from 4× to 8×. No audit threshold was relaxed.

The final strongest-edge measurements at frames 792/919/977/1022/1055/1117/1281 are **8.46/5.18/1.94/5.64/9.89/10.03/4.65**, all below their unchanged local thresholds. Both edge and whole-ROI checks pass. Failed movies, reports and actual repair jobs remain in the local workflow archive; diagnostic scripts and findings are included here.

## Reusable completion rules

`editorial_workflow start` supports a new keyword and measured natural duration. `revise` starts a fresh evidence-bound repair job from a completed parent. Technical success alone cannot approve an iteration: every declared objective needs a current host observation and bound frame evidence, and the current film is checked against its parent. Missing/stale evidence, removed original sound, additional global speedup and failed motion prevent completion. Motion failures now automatically archive the failed render and request repair before final review.

Actual source PCM is reconstructed and compared sample by sample; final AAC windows are separately checked against that source signal. This is technical audio verification, **not subjective listening**. The picture review is performed by the active agents, not a fabricated human approval or an automatic aesthetic score.

R1–R3 remain historical comparison videos with an explicit attribution erratum. R4 is the final delivery. No public video publication or paid service was used. Original source files were hash-verified reuses, not new downloads.
