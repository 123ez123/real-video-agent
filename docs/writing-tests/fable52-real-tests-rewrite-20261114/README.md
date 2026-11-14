# 实测发现稿：用户反馈后的文字修订

前版：fable52-gpt62-audio-20261114。用户指出自问自驳、说教感，本次修改通用编辑规则并重新搜索原始实测；没有改音色，没有调用TTS，没有生成视频。

- script.md：完整新稿、来源和选题收窄说明。
- recording-script.txt：去除来源编号的纯口播文本，仅供审稿。
- research/fact-check.md：逐案例来源、核对范围与未完成验证。
- research/editorial-review.md：具体删改、根因与转场自审。
- research/images/records.json：两张已实际查看的公开图片URL及哈希，图片仅在本机runs保留。
- review-status.json：绑定当前文本；状态仍待用户审核，不是配音批准。

本次只修改Markdown规则/Skill指令与研究稿，未修改Python运行代码；检查了规则路由和git diff，不重跑无关媒体流水线。上一轮984项代码通过的结果是历史记录，本轮未冒充重新执行。旧稿和旧音频保留作对照，但不能再作为当前写作风格已验收样本。
