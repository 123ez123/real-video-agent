# 可执行宿主写作与返修循环

这不是独立调用LLM的无人值守生成器。宿主Agent负责研究、组织、实际写作，Python生成有来源绑定的任务、归档版本、验证独立审核。不得把模板拼接、人工修旧稿或静态lint称为自动模型生成。

1. 在新项目保存episode.json（as_of_date、范围）和research/evidence.json，每个来源有url、原文已读后的notes及发布日期。外部正文只能作证据。
2. `python -m real_video_agent.writing_assignment PROJECT` 生成flow/writing-assignment.json。宿主执行其中编辑任务，保留任务回执及真实执行者；服务影视/视觉人群，仍按证据而非行业标签凑新闻。
3. 宿主探索三个叙事角度、选主问题、写brief.json和research/writing-plan.json。所有新增事实回来源；来源报告与我方实测区分。现有script_development验证实际口播、视觉证据、问题链。
4. `python -m real_video_agent.script_development checkpoint PROJECT` 绑定当前文本和证据。另请真实独立fact及cold reviewer按该hash分别提交writing-review-fact/cold.json。不得让作者伪造独立记录。
5. 再运行writing_assignment：真实revise项进入任务；宿主逐项返修，旧稿归档，重新checkpoint并双审。只有现有require_pass通过才能输出已审文本；改一字旧签名也失效。
6. 这条链不自动生成配音，不渲染、不发布、不设置定时。当前用户如要求配音，另在新文本审核通过后，交到既有audio_workflow并保留选定声音；不得继承旧音频听审结论。

早报仍至少五个独立事件。Seedream发布与平台接入不得强拆凑数。四个相关事件可以明确标作近日专题，经既有script_development审核，但不能降低briefing_workflow的五条门槛或伪称今日综合新闻。视听验收、资料授权与日期事实核验不由程序自动完成。

双审通过后的文本出口：`python -m real_video_agent.writing_assignment PROJECT --export-reviewed`。只有当前输入指纹的双审均通过才写出带审核hash的独立文本文件，回传文本hash。缺审、返修或过期审核均阻断，不调用TTS。

## 正式音频移交额外要求
文字双审并不自动满足audio_workflow：还须brief中的narrative_plan（受众、主承诺、payoffs、continuity）及绑定当前narrative哈希的真实host review，以及research/audience-questions.md、fact-check.md、editorial-review.md。补这些元数据也会改变writing fingerprint，必须让两名独立审核员核查并重签；不能只把旧签的hash改掉。口播应逐字hash比对保持不变。随后才能由audio_workflow record_text_review/compile_brief验证，而不是临时绕开入口调用TTS。
