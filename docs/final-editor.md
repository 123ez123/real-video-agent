# 最终编辑与润色门禁

新 `writing_assignment` 任务默认启用 `require_final_edit`。已有未启用项目保持兼容，原深度/早报模式和配音授权不改。

1. 研究、作者初稿，真实独立事实与冷读先通过。
2. `python -m real_video_agent.final_edit PROJECT` 保存版本绑定的编辑请求与基线快照，幂等重试不重置基线。
3. 第三位实际最终编辑读稿并润色，重点清晰、节奏、决策价值、来源忠实及无新增断言。这是宿主协调的真实编辑，不是关键词打分或CLI自动改写。编辑修改brief的实际text，列明每个改动beat和原因；不改事件身份、证据或偷偷拆并段落。
4. 编辑填写 `research/final-edit-review.json`，绑定base_sha256与当前writing sha256、独立editor、method=`independent_agent_final_edit`、verdict、edits（beat_index/reason）、五方面observations。作者不能冒签。允许审后无必要改动，但必须真实读稿说明，不能强行改字制造进度。
5. 润色变更使原事实/冷读签名失效。两位独立审核员必须再读最终文本、核实修改与来源，按新指纹重签，不能批量替换旧hash。旧稿和签名保留。
6. `script_development check/checkpoint`、正常文字出口均要求最终编辑及当前事实/冷读通过；缺失、过期、明确返修、漏报改动或基线损坏全部阻断。`writing_assignment --export-reviewed`只导出文字，不自动调用声音。

请求本身即启用门禁：即使执行在写配置前中断，重试也不能因配置未落盘绕过。重复begin对同一基线幂等，不把当前改稿默认为新的已审基线。若事实研究需要改证据或重新组织段落，回到写作/研究阶段，在保留旧请求的独立修订项目重新审核，不能重置旧请求逃避检查。

程序只验证身份声明、指纹、字段和完整性，不能验证编辑真的认真审读、语义绝对正确或用户满意。真实观察和独立审稿仍由宿主完成。任何文字/元数据变化对音频移交仍遵守原narrative/audio门禁；最终文字通过不是听审或成片通过。不启用定时和发布。
