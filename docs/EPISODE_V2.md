# 第二轮：通用社区证据与逐句匹配

本轮修改的是 Agent 核心流程，第二条 Neo 2 视频用于验收，不是为单片添加专用剪辑逻辑。

新增模块：`episode.py`（检索与任务状态、选题评分、下载、证据绑定、镜头匹配、补搜缺口）、`community_evidence.py`（原帖截图与测试条件校验）。`minute_voice.py` 增加语速/音高/停顿配置及禁止减速填时长；`minute_pipeline.py` 增加通用社区截图＋原帖视频布局、所有图片慢推、连续动画、字幕防重叠。具体 Neo 2 文案、链接和镜头范围仅在该期数据中。

执行规则见 [AGENT_WORKFLOW.md](../AGENT_WORKFLOW.md)。实际运行目录 `runs/neo2-community`。

## 当前自动化边界

当前会话中的 Agent 自动完成网页检索、阅读、截图和视觉标注；程序随后自动选择题目、校验证据、下载候选、匹配每句旁白与无重复的素材范围、合成、渲染和检查。没有另外启动付费 LLM，也不能说只运行 Python 命令就会自行理解任意网页和画面。

`episode next` 输出下一阶段待办；`episode discover` 实际调用 YouTube 检索；`episode acquire` 从已读证据中的视频链接新增批次，保留失败记录；`episode match` 无合适素材时产生补搜查询而不循环。社区截图来自真实浏览器，保留完整截图与排版裁切坐标，不以摘要卡冒充。

## 本轮真实证据

- DJI 官方视频、Flying Filmmaker、Toronto RC，以及社区原帖所附的 Eoin's mostly bike videos、fod mtb 视频，共五个实际下载且完整解码的文件。
- Reddit 原帖可通过检索工具阅读，但媒体下载 HTTP 403，浏览器出现人机验证。没有绕过；补采 EMTB Forums 的真实原帖截图和帖子所附公开视频。
- EMTB 原帖仅少量可见互动，不声称它是热帖。截图日期是 2025-11-25，未当作当前固件的新评测。侧栏个人总积分不是帖子点赞。
- 原帖链接：[正面体验](https://www.emtbforums.com/threads/dji-neo-2-tips-and-tricks.44226/post-643875)、[复杂环境负面体验](https://www.emtbforums.com/threads/dji-neo-2-tips-and-tricks.44226/post-643894)。两个陈述均为个案，不等于统计故障率。
- [Reddit 跑步反馈](https://www.reddit.com/r/dji/comments/1txg5o0/neo_2_does_a_great_job_tracking_a_400m_jog_for/)保留为明确标注的中文摘要，配图不是发帖者录像。
- 官方限制核对了实际下载的 DJI Neo 2 v1.2 手册第 68–69 页，未把社区猜测当成原因确认。

## 节奏对比

第一条 18 镜头、约 23.9 秒全屏解释卡，语速曾整体轻微放慢；第二条自动匹配 34 镜头，平均约 1.76 秒，全部使用真实视频底层，社区截图慢推并配原帖录像。旁白由 300 字左右提高到 385 字，句间预留停顿从 120 ms 降至 65 ms，TTS rate +18%、pitch +5 Hz，最终语速仍加快，未减速凑时长。

参考片首分钟按同一 FFmpeg 场景阈值检出 21 个画面变化，第一条样片检出 20 个；该数值只能说明像素变化，不能证明节奏相同。第一条的静态卡与叙述密度是更明显的问题，因此本轮修改通用镜头上限、截图布局和配音规则。

尚未完成：直接音频听审、跨不同文件的语义重复检测、任意关键词在脱离当前 Agent 后完全无人值守。样片未发布。
