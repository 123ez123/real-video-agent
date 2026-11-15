# 2026-11-15 项目交接：Windows → Mac

请先读 [Mac 部署指南](mac-deployment.md)，再按需读 [后台验证记录](background-three-video-validation.md) 和 [耗时复盘](background-run-retrospective-20261115.md)。工作分支为 `codex/autoloop-feishu-dashboard`。本文件是实际进度快照，不代表 Mac 已部署，也不代表三条无人值守视频全部通过。

## 当前可接续的能力

- 关键词/人工触发 → 深度调研 → 写稿审核 → 配音和本人听审 → 逐句配画面 → 补搜/返工 → 渲染与技术、视觉检查 → 飞书最终验收。定时触发接口保留，但生产定时未启用。
- 可选 Autoloop、只读本地看板、持续执行 supervisor、有限故障恢复、版本绑定的飞书反馈返工、可观测 usage 记录。
- 原声引用时长与输出帧时钟分开，避免为整数帧截断原话；视频独立交付也必须经过本人最终验收。
- B 站、YouTube、抖音、小红书封面与文案模块保留；GPT 封面目前仍依赖宿主工具。本轮为了快速暴露流程问题，未新生成封面。

没有自动发布；没有开启新付费服务。宿主研究/视觉判断和本人听审不能用脚本假装完成。CLI 后台不是桌面宿主全部工具的等价替身。

## 三条功能验证的真实状态

| ID / 题材 | 当前结果 | 继续处理 |
|---|---|---|
| `resilient-tutorial-01` 布光教学 | 71.8 秒，1080p。技术检查、原声/AAC 校验和宿主视觉复核通过；本人于北京时间 17:19:02 在飞书接受当前视频，状态 `delivered` | 保留当前产物，不重新配音/渲染 |
| `resilient-space-01` NASA 科普 | 47.9667 秒。完整片、QA、宿主复核通过；已通过飞书发送，状态 `waiting_user / delivery_confirmation` | 等本人最终验收；不代按，不重复发送或重新生成 |
| `resilient-chapters-01` 机器人叠衣 | 143.1667 秒。配音已有本人听审；成片 QA 通过。`017` 最终复核提交被路径绑定检查拒绝，状态 `needs_attention / review` | 已在通用代码修复 Path 使用和 Windows 分隔符错误；旧失败 journal 保留，尚未执行受审计的重新提交，更没有最终用户验收 |
| `resilient-news-01` 原新闻负例 | 补搜与访问限制；没有成片 | 作为真实失败记录保留，不计入三条成功 |

NASA 替代原新闻进入三条功能样本，原失败的消耗仍计入记录。机器人片没有满足原 180 秒目标，当前只算缩短范围后的功能样片；不能写成“三分钟稳定”或“八分钟稳定”。本轮有大量宿主干预，不能写成三条无人值守成功。

当前三个 MP4 的 SHA-256：

```text
tutorial b5557034d0d6365a67b72bab0a6592cf25d55d1adcc5516ca35f31f13ef24245
space    8f34cc31e184cc97051172a3598688cb0a8799657d0423d2de1de37840de88db
chapters 8489d33daa730f6f4209b9686858fe2df1ba8a6f40b363ac4bcc7850062d7b8f
```

### 机器人片剩余审核故障的精确接续

实际报错为 `ValueError: Bind chapter boundary review artifacts`。请求中的 `rendered\review\chapter-boundaries.json` 与审核清单规范化后的 `/` 路径比较失败，文件本身存在；之前还修复了 `root[c['path']]` 应为路径拼接的问题。本次先复现了相同分隔符错误，再修为规范路径比较，仍拒绝过期片段 SHA。

`flow/host-submissions/017.json` 是 `submission_failed`，不能删掉再盲目重试。接续者应核对当前 pending、是否已有 `017-result`/输出副作用、全部绑定文件和最终 MP4 SHA；保存复查记录后在同一个项目锁下建立新的审核任务，保留旧请求、失败 journal、调用预算和已批准声音。仅对真实已检查的当前影片提交，最后仍进入本人飞书验收。**本次代码归档没有擅自解锁或重复执行该生产任务。**

## 数据不在 Git 中

当前 Windows 工作副本在 `C:/Users/<Windows用户>/Documents/ChatGPT/ZMT/real-video-agent`。三个项目均在：

```text
D:/自动自媒体/real-video-agent-automation-projects/resilient-tutorial-01
D:/自动自媒体/real-video-agent-automation-projects/resilient-space-01
D:/自动自媒体/real-video-agent-automation-projects/resilient-chapters-01
```

成片在各期 `rendered/one-minute-final.mp4`；配音与审核在 `voice/`、`flow/`，检索/下载/失败记录在整期目录内。Mac 要查看/接续它们，需要私有传输**整个项目目录**并核对清单，单靠 clone 没有视频或声音。

私有中台分别是 `~/.real-video-agent` 和 `~/.real-video-autoloop`，包含任务注册表、队列、账号与密钥。不能直接提交到 Git，不能把 Windows rules 的解释器/路径拿到 Mac 执行。Windows 现有 Feishu listener 未因这次写文档而停止；Mac 先建独立测试应用，正式接管另行排空和切换。

历史原素材、模型、音频、头像以及本机 Skill/Notion 连接不随仓库自动迁移。实际默认声音见 `examples/voices/selected-narrator.json`，不回退旧 B 克隆；速度 1.0，保留停顿和真人原声让位。

## 验证记录与已知边界

- 前一轮 Windows 全回归：**1289 passed、15 skipped、83 subtests passed，216.34 秒**。日志在外部验证目录 `background-20261115/release-final-corrected/pytest.log`。
- 随后章节路径和 Mac Pillow 字体适配的相关回归：**86 passed，8.45 秒**；Remotion `npm --prefix motion run check` 通过。这不是新全量结果，也不是 Mac 实机通过。
- 本次补了 `REAL_VIDEO_FONT_REGULAR` / `REAL_VIDEO_FONT_BOLD`，Mac Noto/PingFang 路径发现和明确错误处理。Windows 默认字体选择保留；ASS、Remotion 的字体回退与缓存仍要在 Mac 实际验证。
- Supervisor 隔离故障恢复 4/4 属于技术测试；真实 owner 文字反馈自动返工还没有完整真人回合，不可声称已通过。
- `reviewed_visual_sequence` 的单源时长 cap 一致性仍是待修事项；本轮素材人工保持非重叠和预算，不用旁路过关。
- 观测到的 CLI token 不是全会话费用，宿主/子代理未暴露的消耗保持未知。不要把 cached input 再加一遍，不把缺失数据当作 0。

## Mac 下一步优先级

1. 新目录安装依赖和字体，验证公共截图、2.8 秒标题、本地转码；保留失败原因，先不跑长片。
2. 隔离技术恢复测试 → 独立飞书应用真实确认 → 新的 60–90 秒真实短片，保留听审和最终验收。
3. 再验证后台模式及一次真实文字反馈的限定范围返工；新输出的审批要重新绑定。
4. 短流程稳定后再推进三分钟，之后才八分钟。旧三片需要跨机器接管时，按迁移指南单独处理数据和审批状态。

工程上下一项最值得做的是把来源绑定、稿件/字幕契约、文字布局与磁盘预检前移，用本地确定性诊断拦截问题，再决定是否调用模型。不要让完整模型回合反复修文件名、路径或已有素材的索引错误。开发工作副本与稳定运行版本分离，避免运行中加载一半修改。
