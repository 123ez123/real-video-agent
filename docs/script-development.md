# 从三个角度到可返修的口语稿

这是宿主 Agent 写作和独立审稿的工作合同，不是本地隐藏 LLM、付费写稿 API、关键词打分器或模仿博主措辞的模板。写手真正读证据、写稿；两个独立审稿任务真正读稿。程序只检查结构、覆盖与当前版本绑定，不能判断真伪、口语效果、画面适配或证明审核者现实身份。

## 工作顺序

1. 先读 `docs/spoken-editorial-workflow.md`、叙事方法与画面文案指导；保留用户已确定的受众、主题和约束。
2. 在 `research/writing-plan.json` 提出恰好三个真正不同的角度。每个角度有 `id`、`core_question`、`promise`、`visual_opportunity`、`limitation`、`evidence_chain`（每项 `source_id`、`claim`、`locator`）。不是同一句标题换三个同义词。指出资料不足的角度，不制造事实补缺。
3. 计划顶层写 `schema: script-development/v1`、真实 `writer`、`selected_angle_id`、`selection_reason`。记录 `question_chain`：每个问题对应实际 `answer_beats`（零起始）和 `source_ids`。先弄清观众的问题，证据和信息贡献，再写段落。
4. `brief.json` 保留原工作流结构。每个 beat 添加 `claim_type`（fact / inference / commentary）、`claim_basis`；推断再写 `inference_boundary`。讲事实时不冒充亲测；推论不能包装成官方结论；不让观众必须看字幕才知道“谁做了什么”。纯主持语句的来源是上下文，不是把礼貌用语假装成需要证明的技术事实。
5. 计划里的 `visual_plan` 按 beat 顺序一一覆盖：`beat_index`、`mode`（source_video / diagram / card / none）、`asset_status`（available / needs_asset / not_required）、`description`、`why_this_visual`、`source_ids`。同一来源的不同阶段也不可互相冒充。缺图如实标缺，不假装已有截图、原片、动画或已完成动态观看。`available` 是作者声明，仍须实际素材检查。
6. 先 checkpoint，再送独立事实与冷读任务。不能给自己换名字写成“独立通过”。

```sh
python -m real_video_agent.script_development checkpoint runs/EPISODE
python -m real_video_agent.script_development check runs/EPISODE
```

只生成文字时到这里停下。工程项目可设 `episode.json` 的 `require_script_development: true`；只要存在写作计划，视频和纯音频 compile 也自动要求本轮两份通过报告，不会弱化原有叙事、听审、画面或用户验收。

## 独立审核与修订

分别保存 `research/writing-review-fact.json` 和 `research/writing-review-cold.json`。报告必须来自真正执行过的不同审稿任务，且均不同于作者。字段：

- `role`：fact 或 cold；`reviewer`：真实任务身份；`method: independent_agent_text_review`。
- `sha256`：check 返回的当前稿、角度、画面计划及证据指纹。
- `verdict`：pass 或 revise。
- `issues`：pass 必须为空；revise 至少一项，每项含 `beat_indices` 与具体 `change`。
- `observations`：每项有 `aspect`、`beat_indices`、实际 `observation`，全部段落都须被观察覆盖。
- fact 方面：source_support、claim_scope、fact_inference。
- cold 方面：angle_distinction、hook、progression、spoken、payoff、visual_alignment。

事实审查要看原始来源/现有可靠证据及其读取范围，不把作者自述“已核验”当新增验证；冷读是静态口语稿审阅，不叫音频听审。可以把审稿任务原报告转换为结构化字段，必须保留原文，不补造审稿者未说的判断。需要补充某一方面时请该任务补审。

有具体问题就返修内容或选题，不靠加免责声明维持坏结构。每轮 checkpoint；当前内容变动使旧审核失效，须重新送审。独立稿件和审核文件按内容 hash 归档到 `research/writing-history/`，历史不覆盖。再次 checkpoint 同一稿件的新增/改动审核也会单独保存。`flow/writing-checkpoint.json` 只是文字进度，不修改 `flow/state.json`。

返回状态：awaiting_independent_reviews、revision_requested、text_ready_for_host_compile。最后一个只意味着已记录的文字审核当前有效，不是程序语义判断、音频听审、用户批准或允许发布。画面计划可明确含未制作资源；文字就绪不等于视频素材就绪。

## 范围与验证

旧项目无计划且未启用此合同则维持旧行为。新项目按本说明使用合同，不为兼容旧测试移除必要的当前审核。未接入自动后台模型或网页审稿表单。

测试覆盖三角度及证据映射、逐段画面、推断边界、不同审核身份、全部段落与方面覆盖、准确版本绑定、坏/半写审核、返修历史、源文件变化、符号链接边界与旧项目兼容；这些测试不自动给某份真实稿件评优。

本轮Linux完整回归：**1340 passed、10 skipped、83 subtests passed**（66.57秒）。新增22项测试；跳过项仍未验证。独立代码审查后修正了身份空格/大小写比较、审核历史留存和问题—回答证据错绑。真实星舰v1已由两位独立任务审成revise并正确进入revision_requested，修订稿另行审核，不沿用旧签署。
