# 讲述优先：结构、衔接和声音放行

用户目标：没有视频也能听懂、愿意继续听。与 spoken-editorial-workflow.md 共用事实审核，不用连贯性掩盖虚假因果。结构和语义判断由宿主完成；程序检查覆盖、绑定、时效和审批，不判断留存或人味。

## 先做哪些决定

1. 核验少量证据，确定本期一个听众问题，以及每条材料如何改变理解或选择。不按搜到的顺序逐条摘要。
2. 完整稿前，列出每段问题和贡献，试写开头及两个相邻话题。递进、对照、回扣、并列均可；没有因果时清楚换板块，不硬编联系。并列新闻不因可换序而自动判坏。
3. 逐处连读上一段结尾和下一段开头，说明前面回答什么、还剩什么、为什么继续听；检查代词、重复总结和问题偷换。桥接要写进实际旁白，chapter_pacing.bridge 只是编辑说明，不会自动念出。保留未解决的衔接问题时必须 revise。
4. 事实审核与连续性审核分开。自审照实标记。情绪须有内容原因，沿用用户当前选定的声音（见 `examples/voices/selected-narrator.json`，已由 B 克隆改为温和日常男声），不靠全程 excited 或全局加速补内容。新声音的选择不等于所有新配音已通过听审。
5. 配音完成先听审再配画面。先短试听是宿主省成本策略，尚非自动切试听的服务。没有听审能力时先停在文字验证，不消耗额度生成等待自我批准的全长配音。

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
