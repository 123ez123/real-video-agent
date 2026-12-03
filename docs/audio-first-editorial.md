# 讲述优先：结构、衔接和声音放行

用户目标：没有视频也能听懂、愿意继续听。与 spoken-editorial-workflow.md 共用事实审核，不用连贯性掩盖虚假因果。结构和语义判断由宿主完成；程序检查覆盖、绑定、时效和审批，不判断留存或人味。

## 正式纯音频入口

用户要求新主题的稿件和音频时：

```powershell
python -m real_video_agent.audio_workflow start runs/NEW_AUDIO --keywords "新主题" --as-of-date YYYY-MM-DD
# 宿主检索、写 brief.json/evidence.json，分别完成三份研究审核文档和 narrative_review。
python -m real_video_agent.audio_workflow reviewed runs/NEW_AUDIO
python -m real_video_agent.audio_workflow check runs/NEW_AUDIO
python -m real_video_agent.audio_workflow generate runs/NEW_AUDIO --free-online
```

当用户明确要求把当前已批准的旁白配成视频时，可用：

```powershell
python -m real_video_agent.audio_workflow promote runs/APPROVED_AUDIO runs/NEW_VIDEO `
  --user-acceptance "用户授权使用当前这版旁白继续制作视频的原话"
```

`promote` 创建全新视频项目，不重写旁白、不运行 TTS。它保留 `script.json`、`voice/timing.json`、`voice/narration.wav` 的原始字节，并将精确用户授权文字绑定到当前三项 SHA-256 组合。时长上限默认至少 240 秒且必须覆盖当前实测时长；章节时长只用于分配现有音频，不会改速。后续 research job 只负责把纯音频来源映射转换为视频证据结构、补充视频来源及视觉规划字段，必须保留原 beat 顺序、文本和来源 ID。控制器固定原选题后下载素材、检查镜头、匹配和渲染；检查完成后跳过 compile/TTS 进入匹配。声音字节或时间线一旦变化，原授权哈希即失效。

`reviewed` 只能在宿主实际读稿、核查来源之后执行，记录当时输入和审核文档哈希，不替宿主审事实。`check/generate` 拒绝缺失/过期的绑定、事实核查文档、内容审核文档、连续性计划。不能只运行绑定命令就宣称语义质量提高。

新建纯音频项目默认开启 `require_script_development`：三角度写稿计划及当前指纹绑定的独立事实、冷读审核必须通过后才能编译配音。缺计划不会退回只做作者自审的旧通道。旧项目未声明该门禁且没有写稿计划时保持兼容；本开关不是独立审核完成的证明。

新项目自动应用当前所选音色，默认原速、自然时长，没有一分钟/三分钟填充配额。现有合成器技术上限为 480 秒，这只是单次资源保护；内容超过时应规划分集或明确扩展长音频支持，不偷偷删掉核心问题或加速。用户不限时长时，不设置倒推字数的 target；先写完有证据的论述。

交付在项目 `delivery/narration.mp3`，附 `recording-script.txt`、`script.md`、`research/delivery.json` 和 `audio-review-request.json`。状态固定为待真实听审；纯音频任务不等待截图/画面，也不冒称视频流程完成。失败保留分类和缓存，重试只生成缺失/变更段落，不用旧成片的审核批准新声音。

历史 `.cache/create_weekly_audio.py` 等仅是旧轮运行记录，不是新任务入口。旧 docs/writing-tests 保留作审计，不作为当前规则覆盖来源。

## 先做哪些决定

1. 核验少量证据，确定本期一个听众问题，以及每条材料如何改变理解或选择。不按搜到的顺序逐条摘要。
2. 完整稿前，列出每段问题和新增发现，试写开头及两个相邻话题。问题用于编辑思考，不强制转成口播问句；先讲实验实际发生的事情，避免替观众设想夸张结论再反驳。递进、对照、回扣、并列均可；没有因果时清楚换板块，不硬编联系。并列新闻不因可换序而自动判坏。
3. 逐处连读上一段结尾和下一段开头，说明前面回答什么、还剩什么、为什么继续听；检查代词、重复总结和问题偷换。桥接要写进实际旁白，chapter_pacing.bridge 只是编辑说明，不会自动念出。保留未解决的衔接问题时必须 revise。
4. 事实审核与连续性审核分开。自审照实标记。情绪须有内容原因，本系列本人克隆声音的私人审片走 [ElevenLabs 原片剪辑路径](private-source-feature.md)。独立 Fish 音频任务沿用其选定的声音（见 `examples/voices/selected-narrator.json`，已由 B 克隆改为温和日常男声），不靠全程 excited 或全局加速补内容。新声音的选择不等于所有新配音已通过听审。
5. 配音完成先听审再配画面。先短试听是宿主省成本策略，尚非自动切试听的服务。宿主没有听审能力、用户也未要求配音时先停在文字验证；用户已明确要求生成供其听审时，完成授权的配音并交付，保持待听审，不能自行批准后续画面制作。

## 实际旁白的连续性契约

新 editorial_workflow.start 和新 revise 默认开启 `require_continuity_review` 和 `require_audio_review`；旧项目不自动迁移。设置 continuity 为 true 时缺失计划会在配音前拒绝；提供了计划的旧项目也会校验该计划。

`narrative_plan.continuity` 最小形式如下。内容只是示意，不是实际审核证据：

```json
{
  "throughline":"普通人离省心还差哪一步？",
  "sections":[
    {"id":"setup","beat_indices":[0,1],"question":"案例做成了什么？","contribution":"展示成果和搭建门槛。"},
    {"id":"ready_tool","beat_indices":[2,3],"question":"不想搭工具怎么办？","contribution":"转向现成工具，解释仍要检查结果。"}
  ],
  "transitions":[
    {"from_section":"setup","to_section":"ready_tool","boundary_beats":[1,2],"relation":"contrast","handoff":"自建工具的门槛。","reason_to_continue":"解释现成工具的用途与剩余人工工作。"}
  ]
}
```

段落的 beat_indices 从零开始，连续覆盖所有 beats，不能遗漏/重复。有章节时每个章节切点也必须成为 section 边界，避免把整篇装进一个 section 绕过审核。没有章节时宿主仍要如实标出每个新闻/话题段，程序不能识别漏标的主题。

relation 可选 progression / contrast / parallel / cause / return。cause 必须另有事实证据，字段合法不证明因果成立。

在已有 `narrative_review.continuity_checks` 中逐边界记录：

```json
{"from_section":"setup","to_section":"ready_tool","boundary_beats":[1,2],"spoken_excerpt":["beat 1 的完整旁白","beat 2 的完整旁白"],"verdict":"pass","observation":"解释实际前后依赖和信息增量，不可只填自然。"}
```

顺序须对应 transitions。遗漏、错配、旧摘录或某一边界 revise 都不能通过。顶层仍绑定 `narrative_review_sha256(brief,evidence)`；重算顶层哈希不能掩盖旧前后句。纯文字测试调用 `validate_narrative_quality(..., continuity_required=True)`，不触发 TTS。

## 配音后的听审关口

### 用户认可声音、只需调整停顿时

2026-11-14 听审反馈：增加空隙改善了分段，但用户仍觉得不自然。后续新选题优先在合成前修正口语和语义段落：一句说完一个意思，身份介绍有完整句末，不把介绍、判断和提纲挤在同一句；相关短句放在同一语义段中生成，不能为了制造停顿把每个短句拆成独立请求。保持已选音色与原速，先测试约30–40秒的钩子、身份介绍及首个解释，再决定是否合成全篇。该时长是经济性目标，不能拉伸音频凑秒数。

短试听也走 `audio_workflow start/reviewed/check/generate`：建独立试听项目，保存完整稿项目路径及摘取范围，只对实际试听文本建立审核和来源绑定。完整版保持文字阶段；试听通过不自动批准全篇。允许宿主按同一模板准备项目，不使用临时单期脚本代替生成入口。停顿版反馈不能被程序解读为已验证新方案听感改善。

用户明确要求整期配音时，直接完成全长合成并交付待听审音频，不能用省成本的短试听策略缩小交付范围。已生成开头若文本、模型、音色、演绎配置与音频/时间戳哈希均匹配，可复用其逐段缓存；其余段落继续生成，不继承旧试听的听审结论。

离线插空隙仅适合原句尾语气已经收住、确实缺少间隙的现有音频。它不能修复连读语调、句中重音或生硬断句。新项目不默认复用插静音计划，也不同时改音色、全局速度和停顿，让用户能辨认变化原因。

先区分语速和信息密度：保留原速与已认可的演绎，在钩子到身份介绍、介绍到正题、案例切换、重要数字后及结论前按语义留出空隙。停顿位置和长短由实际稿件与听审反馈决定，不给每句统一套长静音，不把0.18–0.22秒普通句间间隔当成所有段落的上限。

已有合成音频可使用离线复用入口，避免重新TTS导致语气漂移和额外请求：

```powershell
python -m real_video_agent.audio_pause_revision SOURCE_PROJECT NEW_AUDITION --plan pause-plan.json
```

计划是数组，元素含从零开始的`clause_index`、`extra_seconds`（额外插入0.1–2秒）及可选的`after_text`唯一文本锚点。没有文本锚点时在该段末尾插入；不在最后补静音凑时长。有锚点时必须落在实测词组之间且存在语音空隙，边界不安静就换到完整句末，不能强行切音节。

该入口验证来源哈希、逐样本保留原PCM、完整解码新MP3，并输出从音频零点计时的新词级时间线和停顿记录。不改变稿子、语速或音色；它是单独的待听审试听，不能把源配音的认可继承为新停顿版认可，也不能直接当作旧`audio_workflow promote`兼容输入。未来做视频须显式接入新时间线并重新绑定审核；本命令不自动调用配音、配画面或发布。

编译 → 配音 → `audio_review` 待办 → 配画面/补素材 → 渲染。

任务绑定 `script.json`、`voice/timing.json`、`voice/narration.wav` 的字节哈希，时间戳必须属于当前音频。提交 artifacts 必须包含这三项。review 必填：

- sha256：任务给出的输入组合哈希；reviewer：实际审核者；verdict：pass 或 revise；issues：未解决问题列表。
- pass 时须 `listening_verified=true`、`full_track_listened=true`，listening_method 为 human_audio_playback 或 audio_capable_model。
- observations 是带 aspect、start_seconds、end_seconds、note 的列表；覆盖 intelligibility、continuity、delivery、pacing 四项。时间以 narration.wav 从零开始，timing 的 clause 时间含 start_offset。

程序只能核对声明与文件，不能证明审核者诚实。真实听审检查闭眼能否跟上对象/话题，是否有无理由换段，重要信息能否消化，语气是否服务内容。ASR、响度、字数不算听审。

没有听审条件则保留 pending 并交付未听审，不关配置绕过。已知具体问题可在未听审时提交 revise 和 issues。拒绝会保存脚本、音频、时间戳和审核至 `flow/revisions/<job>-audio/`，然后 repair。输入改变使旧审批失效；待办期间输入变化后运行 advance 会重发审核任务。

这里只审合成旁白。预留原声/标题静默不等于听过原声，也不代表最终混音通过；原声完整性、音乐遮挡与成片听感仍需最终审核。此版未改逐 clause 合成方式；以后用同声音短样本验证是否值得换成语义段落合成。

## 资源与退回

先离线回放，再短试听，最后全长配音。研究、组稿、审稿是职责，不强制每项开一个 Agent。短样本不连贯时回到结构/选材，只有表达不自然才改句子与声音。用正常递进、诚实并列、硬接失败三种输入验证；保留来源、哈希、无重复素材、用户声音和不自动发布的约束。
