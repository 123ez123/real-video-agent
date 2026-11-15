# Platform packaging research

Checked 2026-11-15. This is a production profile for drafts, not an upload integration. The profiles distinguish published platform constraints from project export choices and editorial advice. A recommendation is not a validation rule unless the source explicitly says it is a minimum or limit.

## Shared EZ visual and copy rules

All GPT-generated cover art uses the existing `electric_lime` identity from `minute_pipeline.py`: bright lime (`#d1fe17`), deep background (`#101113`) and off-white (`#f1f2ed`). Keep one focal point, strong contrast and only a few readable words. Use original editorial artwork; do not imitate a frame grab, screenshot, app interface, or an event that the approved film did not show. Copy must point to current film claim IDs and their source IDs. Do not invent first-person use, testing, results, or efficacy. These are project rules, not platform requirements.

Each platform gets a separate crop. The generated/edited image must be recorded locally by the host with provider `builtin_imagegen`, record path and record SHA-256. The record must identify the generated output SHA-256. The packaging module verifies the record and the image bytes; it does not call an image service or infer that the record is authentic.

Generation requests carry an aspect-ratio `reuse_group`. One generated file and its local generation record can be referenced by multiple platform packages when the ratio matches and its dimensions satisfy every receiving profile. Each platform still gets independent titles/descriptions and its own review row. Different ratios require a separate crop/export; the artwork subject and visual concept can carry across without pretending the crops are identical.

## Rules and profile choices

| Platform | Confirmed rule / access | Project export profile | Copy guidance (editorial, not an algorithm claim) |
|---|---|---|---|
| Bilibili | Current Bilibili customer guidance describes two common display crops: 4:3 in archive lists and 16:9 on playback pages; it says update both. Public support article text is indexed but the page was intermittently gated by a verification screen. An official 2018 creator-center article recommended 1146×717 and said under 960×600 could not submit at that time; treat those pixels as historical guidance, not a current minimum. Official Open Platform error codes say title >80 characters is rejected. Description maximum not confirmed. | Export both 16:9 (1920×1080) and 4:3 (1440×1080). These are project picks; the module allows ratio-correct images at/above its configured minimum rather than enforcing an unverified current Bilibili pixel minimum. | Specific topic plus question, mechanism, or demonstrated result. Put the subject early; avoid unexplained jargon and inflated stakes. Example public science titles: [“动画科普AI Agent：大模型之后为何要卷它？”](https://www.bilibili.com/video/BV1RC4y1A7ZU/) and [“关于 AI 的深度研究：ChatGPT 正在产生心智吗？”](https://www.bilibili.com/video/BV1uu4y1m7ak/). Examples illustrate forms only; they do not establish platform rules. |
| YouTube | Official Help recommends 3840×2160 for long-form and states a minimum width of 640; recommends 16:9. File caps depend on upload device: 2 MB mobile, 50 MB desktop. Official video settings give 100-character title and 5,000-character description limits. | 16:9 at 3840×2160 recommended. The module accepts ratio-correct images at least 640×360, so a compliant non-4K generated image is not rejected solely for missing the recommendation. Keep under 2 MB for device-independent compatibility. | Choose a clear searchable promise or a curiosity question, accurately representing the video. Lead with the main subject; give description context and sources. YouTube explicitly advises accuracy, succinct titles and avoiding misleading/sensational framing. |
| Douyin | Official Open Platform video API uses one `text` field for video title and permits at most 1000 characters; no separate description limit was found. Accessible public creator-publishing UI footage indexed on Douyin shows separate “竖封面 3:4” and “横封面 4:3” choices and suggests setting both. This is observed interface evidence, not an accessible official technical specification. No public cover-pixel or file cap confirmed. Do not apply the unrelated 300 MB general image-upload limit as a cover rule. | Produce 3:4 (1080×1440) and 4:3 (1440×1080). These are project export sizes for the observed two crops, not platform pixel specifications. Keep key text/subject within a centered safe area. | Compact spoken phrasing: concrete situation, question, or visible change. Add only relevant tags. Avoid fake first-person testing or outcome claims. |
| Xiaohongshu | Official commerce learning material recommends 3:4 for note/image covers and 16:9 or 9:16 for video-note covers; it recommends a video-note title within 20 Chinese characters and video body within 200 characters in that commerce context. These are recommendations, not universal composer hard limits. General pixel and file-size limits were not confirmed. Official content rules prohibit misleading cover/title mismatches and misleading click lures. | Provide a 9:16 video cover (1080×1920) and a 3:4 feed-safe variant (1080×1440). These pixel dimensions are project choices; ratios reflect the cited creator education. | Useful, concise proposition or question, grounded in the clip. Description gives context, limitations and sources. Keep image clean and text light; do not mimic UI or use bait that the content does not satisfy. |

## Sources and access notes

All checked 2026-11-15.

### Bilibili

- [Bilibili customer post: “投稿篇”](https://www.bilibili.com/opus/1106096748969852979), edited 2026-03-02. Search-index text reports 4:3 and 16:9 common display positions and asks creators to update both. The page returned a verification screen on direct open during this check; rely on the indexed text cautiously.
- [Bilibili Creator Center: web submission refresh](https://www.bilibili.com/read/cv0565906/), 2018-06-08. Historical creator-center upload dimensions and minimum note above; not used as a current hard-size check.
- [Bilibili Open Platform error code reference](https://open.bilibili.com/doc/4/8673959e-f7bb-56e6-6e68-d225f971b81b). Reports title-too-long error above 80 characters. It does not state the description cap.
- [Example: AI Agent animation explainer](https://www.bilibili.com/video/BV1RC4y1A7ZU/) and [example: ChatGPT/AI deep-dive question](https://www.bilibili.com/video/BV1uu4y1m7ak/). Public creator uploads, not official platform policy.

### YouTube

- [Add custom thumbnails](https://support.google.com/youtubecreatorstudio/answer/72431?hl=en): current resolution recommendation, minimum width, formats, device-specific size caps, and 16:9 long-form / 9:16 Shorts recommendations.
- [Edit video settings](https://support.google.com/youtube/answer/57404?hl=en): title 100 characters and description 5,000 characters.
- [Thumbnail and title tips](https://support.google.com/youtube/answer/12340300?hl=en): accurate, succinct titles, searchable or curiosity-led framing, simple readable covers.
- [Video description tips](https://support.google.com/youtube/answer/12948449): unique descriptions and central terms, with contextual source information.

### Douyin

- [Douyin Open Platform: create video](https://partner.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/video-create): title is the `text` field; error reference caps it at 1000 characters; API supports a custom cover image ID or a selected video timestamp. This API does not document cover pixel ratio/size.
- [Publicly indexed Douyin creator publishing UI example](https://www.douyin.com/video/7671656352938315060), indexed with a 2026-08-08 posting date. The rendered uploader text shows separate vertical 3:4 and horizontal 4:3 covers and recommends both. It is a creator-posted UI capture, not official documentation; use it as observed interface evidence only. Exact pixel requirements remain unknown.
- [Douyin Trust and Safety Center](https://trust.douyin.com/transparency): official source used for the public safety/creator-content context, not cover dimensions.

### Xiaohongshu

- [Xiaohongshu commerce learning lesson: cover/title guidance](https://school.xiaohongshu.com/lesson/normal/af0fe7e97bb0433fac9da5d1df52b07f?fromPage=LessonList&jumpFrom=school&uba_index=8&uba_index=9&uba_ppre=8.school_course_detail..1730185003086&uba_ppre=8.school_home..1730192228688&uba_pre=8.school_course_list..1730278866212&uba_pre=8.school_home..1730192228688&viewSource=Lesson): recommends 3:4 note covers, 16:9 or 9:16 video-note covers, 20-character title and ≤200-character commerce video body; these are course recommendations in a commerce context.
- [Xiaohongshu rule against misleading clickbait and cover/title mismatch](https://school.xiaohongshu.com/rule/detail/10101): applies to commerce content and provides examples of materially misleading cover/title framing. General cover pixels and bytes were not confirmed.

## Updating these profiles

Recheck official platform documentation before using a profile for an upload workflow. If a page is unavailable or only an uploader UI can be observed, preserve that distinction in `basis`/`specifications` and mark the hard limit `unknown`. Never promote an export choice, a commerce course recommendation, an observed UI label, or a representative creator title into an official hard rule.

`plan` binds the exact profile-file SHA-256. Default-profile changes make an existing draft stale. A custom `--profiles` file is copied to `packaging/profile-snapshot.json` for portability; without the external file, `check` validates that frozen snapshot. Pass `check PROJECT --profiles PATH` (or `finalize PROJECT --profiles PATH`) to verify that the external custom file is still byte-identical to the plan input.
