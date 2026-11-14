# 授权库音色对照试听 · 2026-11-14

用户反馈：B 版听感不满意，希望试用平台解说音色。该反馈提示需要对照，尚不能把问题归因于用户本人的音色或克隆音色本身。

## 对照设计

- 复用 `audio-first-b-preview-20261114` 的完整七段稿子、情绪标记、分段和停顿配置。
- 仅更换 Fish 的 `reference_id`，均使用免费 `s2.1-pro-free`，请求语速 1.0，保持自然时长，不做后期变速。
- 01：温和日常男声，作者 yejianchao2；依据库标签选择聊天方向。
- 02：许子骋（专业2），作者 ZICHENG XU；依据库标签选择专业讲述方向。
- “聊天”“专业”是选型依据，不是已经通过听审的质量结论。不同音色的固有节奏仍会让时长不同；同参数对照不能完全隔离合成的随机性。

## 来源与费用边界

本次实际查询 Fish `/model?licensed=true&language=zh`，候选返回 `licensed=true`、`source=pvc`。这是平台授权的公共音色，不将其标为已核实的官方自制解说员。未更改生产默认音色，没有使用付费模型。

- [授权音色查询字段说明](https://docs.fish.audio/api-reference/endpoint/model/list-models)
- [公共音色调用示例](https://docs.fish.audio/developer-guide/sdk-guide/cookbook/discover-library-voice)
- [模型价格说明](https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits)

## 审核与交付

交付 JSON 记录实际时长、文件哈希、完整解码、峰值和削波检查。上述检查只能证明文件技术状态，不能证明亲和力、发音、情绪或衔接自然。当前没有实际听音能力，听审状态保留为 `awaiting_user_listening_review`，由用户播放比较。

01 实测 49.82 秒，02 实测 71.14 秒。两份 MP3 均完整解码成功，WAV 削波样本数为零。请求语速相同不代表听感节奏相同，没有为追求一分钟而拉伸音频。

音频保存在本地 `deliverables/audio-voice-compare-20261114/`；Git 仅存档非敏感的输入配置和验证记录。原 B 版文件与生产设置保留。

生成过程中，02 的第 3 段首次请求出现 TLS 校验或握手失败。保持证书校验开启，以原参数重试成功；此前已完成的音频按缓存复用，没有改写稿子来规避错误。

建议比较同一处：“那不想折腾工具，只想让 AI 帮忙检查一篇文章呢？总该省心了吧。”重点听转折是否像自然接话、反问是否用力过头，再比较“好家伙，十年就这么多出来了”是否有生硬表演感。
