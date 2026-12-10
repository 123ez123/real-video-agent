# 多话题简报：真实资料解读版

此入口将**已经认可的原配音**与真实官网截图、官方配图、官方演示片段及短暂编辑说明混剪。它不取代单题 `editorial_workflow`，不重写稿件、不调用 TTS，也不等于只使用原创卡片的 [结构样片](briefing-storyboard-preview.md)。原正式电影工作流及其审核门禁保持不变。

## 前提与入口

先通过 `audio_workflow promote`，使用用户真实认可原话移交当前配音。保持批准包的 script、timing、WAV 不变。在目标项目中准备实际取得、检查过的本地素材和 `research/film-plan.json`：

```sh
python -m real_video_agent.briefing_film runs/VIDEO_PROJECT
```

命令不下载素材、不联网、不公开发布、不创建定时，也不是无人值守新闻服务。宿主仍负责新闻事实、素材语义、证据匹配和独立视觉审核。

## Plan 最小形状

以下数字、来源和哈希仅示例。实际 shots 必须覆盖整段原配音和全部 beats，不可直接拿示例当完成输入。

```json
{
  "scope": "private-source-news-film",
  "edition": "2026-11-16",
  "sources": {
    "story-id": {
      "url": "https://example.org/original-release",
      "author": "原作者或机构",
      "title": "原资料标题",
      "published_at": "2026-11-15",
      "rights_note": "实际许可信息、拟用范围和仍待确认的权利问题"
    }
  },
  "shots": [{
    "beat_index": 0,
    "start": 0,
    "end": 7,
    "kind": "screenshot",
    "source_id": "story-id",
    "path": "assets/original.png",
    "sha256": "填写实际素材SHA256",
    "source_url": "https://example.org/actual-captured-page",
    "label": "原文截图",
    "headline": "简短新闻标题",
    "crop": [0, 0, 1000, 700],
    "summary": ["与原页面分区显示的中文摘要"]
  }]
}
```

- `source_id` 必须属于对应 `brief.beats[beat_index].source_ids`。来源必须填写 HTTPS URL、作者、标题、发布日期及权利说明。`source_url` 可记录不同于主新闻来源的实际截图页。
- `start/end` 是**裸 WAV 时间轴**，不加生产画面的 0.35 秒偏移。25 fps 四舍五入对齐；每段边界取下一 clause 的 `raw_start`，最后一个 end 为裸 WAV 实测时长。必须顺序覆盖全部 beats，无间隙或重叠，单 shot 不跨 beat。
- `screenshot`：标签为 `原文截图` 或 `官网机器译文`；`image`：标签为 `官方配图（非实测）`。原文件保持不变，`crop` 为原图像素 `[x,y,width,height]`，只作明确裁切、等比缩放和留边，不重绘页面文字。
- `video`：标签为 `官方演示`，必须给 `source_start` 秒数及本地 path/hash。只能取真实存在的源片段；不得越界或重复利用同一素材的重叠区间来循环填时。保留批准旁白，不混入素材音轨。
- `editorial`：标签为 `中文摘要`，需要简短字符串 `summary`，无需 path。它是编辑说明，不是假产品界面或模型实测。
- 截图、配图、编辑说明每 shot 不超过 8 秒；连续真实视频可以更长。其他类型的 `summary` 可为字符串或最多两行短字符串列表，在独立区域显示，不覆盖原文。过长标题、来源或摘要会报错，不自动缩成不可读小字。

## 证据、权利与审核

真实来源不代表已获得公开再传播许可。`rights_note` 记录现有依据与缺口，不自动授予版权许可；输出明确 `rights_clearance_verified: false`。公开使用前仍须完成适用权利核查。机器译文必须明确标示，并对照原文确认关键含义。

官方宣传、官方演示、社区独立实测、编辑解释应分开。没有真实产品截图或实测结果时必须如实说明，不能用原创示意或其他模型的画面冒充。资料不足应补充查证或调整可诚实交付的范围，不能靠循环、同图机械换裁切或假审核凑成片。

## 输出和状态

每次在 `source-film/run-UUID/` 新建目录，生成 `briefing-source-film.mp4` 与 `film-qa.json`，旧产物不被覆盖。校验绑定当前批准音频、plan、素材哈希、项目内路径及渲染前后输入一致性；执行完整解码和时长检查。

成功状态仅为 `awaiting_independent_visual_review`。`formal_film_complete`、`actual_listening_verified`、`published`、`scheduled` 均为 false。独立审核者须实际查看当前 MP4，结论绑定当前输出哈希，检查字幕、素材对应、标注、可读性、覆盖完整性及填充问题。原旁白获用户认可不代表最终视频或最终混音已听审。渲染或机器检查不能替代这些结论。

### 跨新闻编辑归纳的署名

开场或结尾综合多条消息时，可为 `editorial` 或 `motion_graphic` shot 添加 `source_ids: ["story-a", "story-b"]`，至少两个不重复来源 ID 和两个不同原始 URL，必须包含该 shot 的 `source_id`，全部存在于 `plan.sources` 且绑定当前 beat。真实视频、截图、配图等其他画面类型禁止此字段。每个来源仍须具有完整 metadata；ID/URL 不同并不能自动证明新闻事实具有独立佐证，语义审核仍由宿主负责。

此时画面署名改为“中文摘要 · EZ编辑归纳 · 多来源”或“原创机制示意 · EZ编辑归纳 · 多来源”，底部为“多来源 / 各条来源见对应画面 · 期次”，不将整期编辑结论错误署给第一家机构。单一来源 shot 保留该原作者署名。

### 可选动态版：不以截图推拉或视频容器充数

旧计划仍可渲染资料版；动态版须显式提供 `dynamic_policy: {"max_static_ratio": 0.2}`，阈值只能设为 0 至 0.2。静态图像/编辑字卡占比超过阈值即拒绝。视频 shot 必须同时给出宿主实际查看后写的 `motion_observation`（具体发生什么动作或信息变化）和 `motion_class`：

- `official_demo`，标签 `官方演示`；
- `screen_recording`，标签 `来源操作实录（非本方实测）`；
- `official_animation`，标签 `官方动态图解`，不归入操作实录。

新增 `motion_graphic` shot，标签 `原创机制示意`，不需要媒体 path，使用白名单参数，例如 `motion: {"mechanism":"flow_check", "labels":["请求","工具执行","结果检查"], "step_seconds":1, "rework":true}`。它解释令牌传递、工具处理、结果检查及返工，明确不是产品界面或实测；单段最多30秒。文字标签固定，不使用截图慢推或字幕运动冒充动态。参数只接受 mechanism、labels、step_seconds、rework 和可选 status_labels，不执行外部代码。

10秒独立演示入口：`python -m real_video_agent.briefing_motion /tmp/NEW-flow-demo.mp4`。拒绝覆盖已有文件。

QA 的 `motion_coverage` 分别统计官方演示、操作实录、官方动画、原创机制动画、静态及未核实视频的秒数。宿主观察文字是可追责记录，不是程序对真实运动的自动认证。静态≤20%也不保证好看或足够以实录为主体，仍须独立审核当前成片的真实动作、图解解释价值、旁白对应及全片节奏；不得用全片原创动画取代缺失的真实演示。

用户要求把原片和录屏作为主要画面时，可在 `dynamic_policy` 增加 `min_source_video_ratio`。例如 `0.8` 要求至少八成成片时长来自可定位的官方操作演示、官方模型实际输出或社区操作录屏。`source_video_ratio` 按最终切片时长计算，官方解释动画、原创动效、截图或未核实视频均不计入这项比例。下载并检查原片后再定稿；如果需要用对照表，优先在观众看过对应结果后短暂显示。

机制语义必须与新闻相符。`mechanism: "sequence"` 是无返工、无返回环的三阶段串行机制，适合资格→领取→账单等顺序关系；`flow_check` 才包含工具处理、检查及可选返工。可选 `status_labels` 只接受 `process/check/retry/return` 四个键，每条1至20字符且无换行，以适配人工协作等语义；节点改名不能掩盖不相符的过程说明。

动态计划自动使用紧凑上边栏与 `1200×520` 媒体区域（画布 `1280×720`，左上角 `40,80`），保留固定中文字幕区。真实视频不再叠加重复长免责声明，但画面类型、来源作者和日期仍明确；原创机制画面自带非界面/非实测标识。可选摘要合并成底部一条短行，过长报错而不挤小媒体。旧资料版布局不变。

### 用户委托直接制作，但新配音尚未听审

“直接做成片给我看”是私人制作委托，不是用户已经听过新稿配音。不得用这类原话调用 `promote --user-acceptance` 来写听审通过。独立私人草片入口：

```sh
python -m real_video_agent.audio_workflow prepare-video-draft runs/NEW_AUDIO runs/PRIVATE_VIDEO --production-authorization "填写实际的私人直接制作委托说明"
```

源项目必须为当前独立事实/冷读双审通过的音频项目；编译稿、文字审核绑定、原配音与 timing 必须一致。此入口只读检查源项目、复制精确文件，不生成 `audio-review.json` 通过记录，不创建原正式控制器 flow，不调用 TTS。目标的 `research/production-authorization.json` 绑定音频包及全部当前稿件/审核输入，限定 `scope=private-draft-render`，明确 `actual_listening_verified=false`、`user_audio_acceptance=false`。

私人目标的 `film-plan.json` 须显式添加 `"authorization_mode": "private-draft-render"`。未指定时仍要求默认已认可音频门禁；错误 scope、缺授权、旧哈希、修改稿件/配音/审核文件均拒绝。目标的 brief、evidence、episode 和审核记录保持原字节不变，新增视觉编排放在 film-plan 与素材目录中。

该通道仅允许私人草片渲染，结果仍待独立画面审核，明确未听审、非正式电影控制器完成，不授予公开发布、定时或免除最终声音质量检查的权限。真实听审不可由机器解码、文字审稿或制作委托替代。

### 超过五分钟的导出回归

在装有 FFmpeg、DejaVu Sans 和项目测试依赖的 Linux 环境中运行：

```sh
RUN_LONG_FILM_QA=1 python -m pytest -qs tests/test_long_source_film.py
```

三组工程片使用带时间码的合成画面和每秒一次的音频标记。分别覆盖 305 秒单镜、318 秒 29.97 fps 素材的 18 次镜头编排，以及 325 秒 23.976 fps 素材的 65 镜编排。原始音频较画面更长的独立反例用于检查素材边界。长片用例验证成片帧数、两条媒体流的时长、音频规格和标记出现的时间。实际选题的素材可得性、稿件节奏和手机听感需要另外试片。

交付前完整播放当前导出的成片，按[观众复审规范](final-viewer-review.md)记录检查结果。
