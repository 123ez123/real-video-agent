# 星舰写稿工作流实测

最终稿：[FINAL-SCRIPT.md](FINAL-SCRIPT.md)。八段、约292字，实际配音时长未测。

本例展示真实独立审稿返修，而非作者自评分：

|轮次|实际变化|审核状态|
|---|---|---|
|v1|三种不同角度，选历史飞船终点对照|事实与冷读均revise|
|v2|标题明确上面级、补年份、落地改接住、捕获句切捕获画面|中间修订，没有单独冒签通过|
|v3|核心问题前置，马上回答海上溅落，删重复/模板投票，收束同舰复飞证据，取消固定14秒|两位独立任务各自复审pass，冷读另实际补读角度与画面计划|

原始独立报告在reviews/。写手自己的稿和修订说明保留，不以协调者摘要冒充逐字原报告。

round-v1和round-v3包含可运行的通用结构化输入、指纹、审核报告及不可变历史；转换记录引用独立原报告哈希，不新增审稿者未给的通过判断。

```sh
python -m real_video_agent.script_development check docs/script-development/starship-20261115/round-v1
python -m real_video_agent.script_development check docs/script-development/starship-20261115/round-v3
```

预期：v1 revision_requested；v3 text_ready_for_host_compile。所有actual_listening_verified和user_approved仍为false；五段原创示意未制作。生产待办特别包括beat7画面保持语义、时间字幕和结尾复飞不确定性，见production-todos-v3.md。没有新TTS、付费调用或公开发布。

来源范围按evidence.json和各审稿报告保留：官方媒体描述已读取，旧视频本体下载失败；Reuters关键事实沿用原研究交接，本轮没有重新取得完整正文。不能把检索/抽帧或文字pass说成完整视听验收。
