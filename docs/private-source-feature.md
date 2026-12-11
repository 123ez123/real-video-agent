# Narrated original-footage review cut

Use this private render for a researched single-topic edit when the owner requests
a video with demonstrations, source dialogue or evidence-led comparisons. Retain
the source selection and reading notes in the episode. Reserve formal approvals
for the existing workflow. Run with the preview dependencies plus FFmpeg with
libass and Noto Sans CJK SC installed.

`python -m real_video_agent.source_feature PROJECT` reads `PROJECT/feature.json`
and writes a new review directory on every invocation. The plan has scope
`private-source-feature`, a short display `brand` and an ordered `shots` array.
Each shot has a unique `key`, a `kind`, a `title`, a visible `credit` and the
original `evidence_url`. The available shot kinds are:

- `footage` and `still` use a local `media` path, original HTTPS `url` and
  `sha256`. Footage has an optional source offset `at` in seconds.
- `native` uses the same inputs as footage, plus a `duration` and optional
  `sound_label`. It plays source sound, with the narrator and captions absent.
- `chart` uses a short `kicker` and one to three `items`, each a two-element
  array of display value and label. Percentage values use a 0–100 scale.
  Optional `highlights` maps a zero-based row index to a [start, end] interval.
- Narrated shots include the exact `text`, a mono 48 kHz 16-bit PCM `voice`
  file, and an `alignment` JSON containing that text and the recorded Edge
  WordBoundary events. Optional `native_tail` leaves a source-sound window.
- A `comparison` on footage supplies a second original `media`, `sha256` and
  `url`, two `labels`, and the shot-relative second `from`. Both streams use
  the same source clock. Use it only for corresponding before/after samples.
- A video `callouts` array works in either this renderer or the established
  briefing-film renderer. Each annotation has shot-relative `start` and `end`,
  plus a short `title` and `detail`. It keeps the clip playing underneath.

`review.json` binds the output, plan and inputs by SHA-256, with the exact frame
ranges. Inspect the current output at each comparison and listen through the
final audio or report the available verification. A successful decode does not
establish subjective listening quality or repeatable generation across topics.

For the default EZ channel narrator, set `ELEVENLABS_API_KEY` in the runner
environment and add `--elevenlabs` to
the render command. It checks the signed plan, uses the returned character
timestamps, and reuses verified recordings on later edits. New Chinese clone plans for this series specify `"elevenlabs_model": "eleven_v4"` before signing the plan. The V4 path selects voice ID `13SIKAkwMEHYXyDYdGRl` by default. Specify an explicit `elevenlabs_voice_id` in the plan only when the owner selects a different voice. Generate natural Mandarin through the v4 dialogue endpoint. For future channel videos, play the narration at 1.2× with pitch preserved and scale character timestamps by the same factor. Keep source footage and music at original speed. Existing plans that omit the field retain their Multilingual v2 settings and cache identity. API keys belong in the environment.

For an original test animation, use `local_demo` with its project-relative
`source`, source `sha256` and `description` plus the existing media hash and
an on-screen credit naming the production test. To add a continuous music
bed, set `music_bed` with project-relative `media`, `sha256` and `credit`.
During narration, normalize the source to −18 dBFS RMS and attenuate it by 22 dB (about −40 dBFS before the master mix). Fade clip edges over 0.20 s. A designated source-only tail ramps up over 0.25 s. The music bed targets −30 dBFS before the master mix, with a broad 2.2 kHz cut and short fades for source-only passages.

## 已确认的单题节目包装标准

纯包装页（标题、数据、结论、试听引导）使用原生 1280×720 暗绿柔光，细微抖动、缓慢移动。一个画面集中讲一个重点。新项目在 chart 镜头填写 packaging.headline，可选 packaging.detail。主句用大字，小字只补充听点、比较条件或单位。来源与口播字幕保留各自位置。文案过长时先改写，必要限定和数据要保留。历史 items 按条轮显。

示例：大字「听重音、停顿和语气」，小字「Eleven v4 · 中文试听」。用实际导出截图检查文字留白与渐变色带。此版式只用于整屏包装页。官方视频、社区实测、剪辑画面走原有镜头模板。

按本期审片节奏组织模型对比：简短交代官方定位，尽快进入有署名的实测或官方样片，给原声独立试听窗口，再按使用场景给结论。旁白先删重复和空等，参考本期略快的语流，按中文听感把握速度。原声试听按原速，示例片长不作为固定时长。

新旁白优先按完整句或自然段合成和拼接，保留每次合成的起音、尾音和自然停顿。字级时间戳供字幕和画面定位，改画面时让旁白跨镜继续。需要删一段旁白时，把接缝移到实际静音或稳定底噪处。若没有安全区间就重录完整句，淡入淡出放在留出的静音余量内。独立素材渲染把既有余量分到旁白两端，字幕与旁白按相同偏移定位。
纯文字主标题横跨中部居中放大，小字居中跟随；根据标题长度适配字号，避免单侧出现大块闲置空间。
居中大字与左文右图都可使用。纯包装背景叠少量极细白色发光粒子，沿外围缓慢漂移，避开主标题和小字。用于固定环节的配图可复用；展示实际效果时优先截取本期已核实的原素材。
纯文字包装优先使用居中大标题版。微粒保持细小柔光，缓慢漂移，在手机尺寸下应能辨认位置变化。

2026-12-02 用户确认默认包装：以《居中大标题_微光轻漂.mp4》12 秒审片为准，暗绿柔光、居中大标题和一行辅助小字，细白粒子柔光轻漂。审片文件 SHA-256 为 203eaff8188186291acb58d4d6166e0a564a876d4ade47ac3c8f284e8040dfe0。

纯包装只承担短提示或结论。按实际旁白时长检查相邻包装页的累计停留，超过 5 秒列入审片提示。口播还在展开时，优先切回与句子对应的实测动作、界面操作或官方演示；提前切入或延续旁白，保留自然语速。拿不到案例原片时可制作明确署名的动态示意，切勿当作实录。粒子、换标题和推拉静态截图都不能替代动作。查看 review.json 的 long_packaging_runs，逐段处理，确需读表的按信息量保留。

交付前完整播放当前导出的成片，按[观众复审规范](final-viewer-review.md)记录检查结果。
