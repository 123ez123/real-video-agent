## 已确认 MG 标杆

后续适用节目默认参照 [亮绿活泼 MG v4](docs/approved-mg-standard.md)，
精确版本见 [参考清单](docs/approved-mg-reference.json)。样片入口现在默认 electric_lime + lively；
完整节目由宿主按同一设计语言适配，不是自动套用固定 18 秒。新成片仍独立审核。

# 真实素材视频 Agent

## 当前制作流程与跨设备接续（2026-12-03）

新设备直接克隆本仓库默认分支。已有制作设备可继续跟踪 `dot/visual-first-briefing-20261201`。本次同步将这两个入口更新到同一提交。切换前检查本地修改，用 `git pull --ff-only` 获取更新。历史交接记录按原日期保留。依赖和系统工具见 [Mac 部署指南](docs/mac-deployment.md)。

1. **发现选题**。早晚选题运行 `python -m real_video_agent.briefing_intake runs/intake --edition morning`（晚版用 evening）。手动指定题目运行 `python -m real_video_agent.aihot_source runs/discovery --endpoint search --query "主题"`。两者都保存回执；重复进入同一版次会复用已有研究。以接口返回的时区、日期和窗口判断时效。选题日报推荐三条供用户挑选。
2. **核实与备料**。跟到官方公告、项目发布记录和作者原帖，查看独立实测、评论、失败案例和演示原片。以动作时间码、来源和下载哈希绑定可用画面，标明转载及尚待核实之处。证据有缺口时回到研究或补素材。见[调研流程](docs/topic-research.md)。
3. **编稿与审稿**。写清动作、收益和观众会自然追问的问题。单条视频从一个可核实的细节展开；多条视频先检查领条原片。事实、冷读、最终润色分别审当前稿，返修改稿后重审，再进入批准的配音或制作步骤。
4. **配音、剪辑与混音**。本系列使用本人授权克隆声音的单题审片走 [ElevenLabs 原片剪辑入口](docs/private-source-feature.md)，新中文计划指定 V4。Fish 纯音频入口服务于明确选择该声音的任务。换声音需按本期授权执行。按真实旁白时间切画面，留原声试听窗口，检查手机单声道和包装页的连续停留。
5. **验收和发布后复盘**。先做导出、音轨和画面技术检查，再实际听审、审片，意见绑定具体版本。验收成片后可准备各平台封面和标题；发布及数据回收按授权和实际发布链接执行。仓库目前提供数据交接记录，尚未自动采集平台留存和评论。见[发布后交接](docs/post-delivery-agents.md)。

### 两种节目模式并存，先按交付范围选入口

已认可多话题配音需要真实截图与官方演示混剪时，使用 [资料解读版视频入口](docs/briefing-source-film.md)。它区别于原创卡片结构样片，仍需独立画面审核和公开使用前的权利核查，不自动发布或定时。

- **单题深度解说**：保留原功能。只要稿件和配音，用 `audio_workflow start/reviewed/check/generate`，见 [纯音频工作流](docs/audio-first-editorial.md)；需要完整真实素材视频时用 `editorial_workflow start`，见 [通用视频工作流](AGENT_WORKFLOW.md)。不要把单题入口当成多条新闻简报。
- **多话题科技 / AI 简报**：用 `briefing_workflow start/check/compile`，见 [多话题简报工作流](docs/multi-item-briefing.md)。文字简报先总览，再同序详解；视频简报用 `start --visual-first`，先锁定领条画面；至少五条可靠独立事件，通常十条以上，不设十条硬上限。宿主负责研究和写作，当前稿须真实独立事实审核、冷读审核与返修；程序检查结构及绑定，不自行证明新闻真实。

```sh
# 新建文字期次：日期占位符须换为真实核验日期和新闻窗口
python -m real_video_agent.briefing_workflow start runs/NEW_BRIEFING --as-of-date YYYY-MM-DD --window-start YYYY-MM-DD --edition morning
# 宿主研究、撰稿和独立审核完成后
python -m real_video_agent.briefing_workflow check runs/NEW_BRIEFING
python -m real_video_agent.briefing_workflow compile runs/NEW_BRIEFING

# 只有另获配音授权时：移交原文，不在 prepare-audio 阶段调用 TTS
python -m real_video_agent.briefing_workflow prepare-audio runs/NEW_BRIEFING runs/NEW_AUDIO
python -m real_video_agent.audio_workflow generate runs/NEW_AUDIO --free-online
```

`--edition evening` 只选择晚报标签，不创建闹钟。配音凭据按获准用途另行提供，不写入仓库；沿用当前已选声音，不自动切换收费模型。新音频需要真实听审。

**直接制作但新配音尚未听审：**仅在用户实际委托私人直接制作时，用 `audio_workflow prepare-video-draft SOURCE_AUDIO DEST_VIDEO --production-authorization "实际制作委托说明"`，并在 `film-plan.json` 显式指定 `authorization_mode: "private-draft-render"`。此通道要求当前稿件独立双审、绑定音频和授权输入，不写音频认可或听审通过，不进入正式控制器完成状态。新配音尚未听审必须如实标明；制作委托不等于用户听过。详见 [资料解读版与私人草片](docs/briefing-source-film.md)。动态模式区分真实演示、来源实录、官方动画、原创机制和静态占比，需要宿主实际运动观察与独立审片，不能靠截图缩放或视频容器冒充动态。

**从已认可配音进入视频：**使用 `audio_workflow promote SOURCE_AUDIO DEST_VIDEO --user-acceptance "用户当前认可原话"`，原样保留声音并进入素材研究，不重新写稿或合成。单题与多条均须保留实际授权范围；认可配音不等于批准最终成片或发布。可选 [结构样片入口](docs/briefing-storyboard-preview.md) `python -m real_video_agent.briefing_preview DEST_VIDEO` 需要另行编写逐段 `research/preview-plan.json`，只输出标明性质的原创示意与字幕，不能冒充真实产品截图、实测录像或正式素材电影完成。

**动态样式正式基线：**用户已确认 `electric_lime + lively` 的 18 秒静音 v4；后续采用 [标杆规范](docs/approved-mg-standard.md) 并对新节目独立审核。样片入口默认已接入，显式旧配色与 classic 保留。Pillow/FFmpeg 原创字形 MG，不使用第三方动画模板；旧线框片头和 A/B/C 配色不是标杆。Remotion 仅 TypeScript 检查通过，真实渲染仍未验证。历史实验见 [记录](docs/motion-style-audition.md)。保留运动诊断，不为过指标晃字晃窗；每次新输出仍需要真实来源、连续画面审查及当前 hash 绑定的验收。

**字幕修复：**口播字幕先按实测词对应的句号、分号等句界分组，再控制长度；同句短残尾合并或重平衡，不跨句借词、不延长测量时间。

**本轮验证与剩余范围：**2026-11-16 新增动态资料解读、机制动画与未听审私人草片通道后，Linux 全回归 1454 passed、10 skipped、83 subtests passed；十条稿件和配音已交付，约 5 分 56 秒结构样片完成技术检查及抽帧修正。技术通过不代表宿主实际听过或完成整片观看。正式片仍需真实来源素材、使用权审查、逐句画面匹配与当前输出的最终视觉验收；控制器仍保留素材研究待办。计划中的早 7 点 / 晚 17 点不代表已启用定时，当前未设置定时、未自动发布，也不是脱离宿主的无人值守服务。

## 历史部署与验证记录


**历史 Windows 验证：**2026-11-15 Windows 全回归 1289 passed、15 skipped、83 subtests passed；随后章节路径与字体兼容相关回归 86 passed，Remotion 类型检查通过。三条功能影片目前一条本人验收完成、一条等待最终验收、一条审核提交受阻；详见 [后台验证状态](docs/background-three-video-validation.md)，不能宣称三条无人值守通过。

新增可选 [Autoloop + 飞书确认 + 本地任务看板](docs/autoloop-deployment.md)：保留原生产入口，只接手动触发，未开启定时生产。三次真实中台技术短流程和真实飞书确认续办已验证；它们不等于完整无人值守成片通过。计划见 [接入计划](docs/autoloop-integration-plan.md)，实测和剩余限制见 [验收记录](docs/automation-evidence/README.md)。2026-11-15 接入阶段完整回归 1025 passed、14 skipped、83 subtests passed；后续相关模块回归 88 passed。

当前阶段：**关键词入口已接入带进度记录的自动调度器：选题、检索、下载、原帖截图、逐句配画面、配音、剪辑、素材不足补搜和审核返工。宿主 Agent 执行搜索/截图/视觉判断，本地程序执行确定性阶段；尚不是脱离宿主 Agent 的无人值守服务。**

2026-11-14 历史回归：984 passed、14 skipped、83 subtests passed。通用入口见 [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)，四轮记录见 [迭代交付](docs/iterations/README.md)，极端检查见 [STRESS_TEST_PLAN.md](docs/STRESS_TEST_PLAN.md)。

**先按交付范围选入口。** 只做稿件和试听时，使用 `python -m real_video_agent.audio_workflow start`，按 [纯音频工作流](docs/audio-first-editorial.md) 完成事实、内容和衔接审核，再执行 `reviewed`、`check`、`generate --free-online`。它自动加载当前已选 Fish 音色；审核绑定失效则停止，不回退旧音色，也不为纯音频启动素材下载或渲染。下方 `editorial_workflow` 用于完整视频。旧固定一分钟入口仅供明确要求固定时长或历史复现，不能当成新口播的默认流程。

新入口默认自然时长、亮绿包装和 expressive_natural 分句配音，跟随实测解说及有目的的原声窗口，不再强制一分钟。原声期间旁白、附加音乐和本片字幕让位；截图连续慢推近。修复后的第四版为 72 秒，原声 12.1 秒、全局 tempo=1.0，视频不额外倍速。激情和自然度仍需实际听审，不能用技术检查替代。

```powershell
.venv/Scripts/python.exe -X utf8 -m real_video_agent.editorial_workflow start runs/new-topic --keywords "近期 AI 模型的社区真实测试" --as-of-date YYYY-MM-DD --free-online
```

在 Agent 中提出关键词后，Agent 持续处理调度器的工具任务直至成片；单独运行此命令会等待宿主处理工具任务。结果、补搜和返工都记录在该期 `flow/`，不会偷偷启用付费模型或自动发布。

本仓库保存源码、测试、说明和研究编排样例。`runs/`、`deliverables/`、下载素材、配音、模型和虚拟环境不进入 Git；本次四版成片另按用户要求存入私有 draft release，未公开发布。样例内的本机路径和历史哈希是执行记录，重新下载后必须重新验证；不可直接当成新环境的验证结果。

2026-11-12 接手原始源码包，57 个清单文件哈希全部匹配。原包说明保存在
`docs/README-package-original.md`；`SOURCE_SHA256.json` 是原包校验清单，不代表修改后的源码。

本机验证：X 2 条、YouTube 2 条、B 站 2 条，NASA 和 NVIDIA 官网合计 4 个不同视频文件。
另重复下载一条验证反序批次，总计 **11 次成功、10 个不同哈希**；均做完整解码和哈希复查。
不能据此保证任意视频都能下载，也不能把不同平台/哈希当作不同事件或独立证据。

- [接手报告与下一阶段建议](docs/TAKEOVER_REPORT.md)
- [全部真实下载记录](evidence/audit-final/report.md)
- [机器可读完整记录](evidence/audit-final/records.json)
- [下载 Skill](skills/download-source-video/SKILL.md)
- [当前与历史渠道状态](skills/download-source-video/references/channel-status.md)

## 本机运行

已验证 Windows、Python 3.14.5、yt-dlp 2026.10.26、Node 24.15.0，使用本机 FFmpeg。
场景索引采用新版 `-/filter:v`，要求 FFmpeg 7 或更新版本；其他版本尚未复测。

在本目录 PowerShell 中：

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -e '.[downloads,minute,test]'
./.venv/Scripts/python.exe -m real_video_agent download-doctor
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe skills/download-source-video/scripts/test_workflow.py
```

接手阶段历史结果：原有核心 **277 passed、14 skipped**；新增下载测试 **15 passed**；
合计 **292 passed、14 skipped、83 subtests passed**。独立下载回归 **3 passed**。
跳过包括 3 个未提供真实语义模型的测试，以及 11 个本机无符号链接权限的安全测试；
不把跳过计为通过，不为测试修改系统权限。模型推理和听感未验收。

## 下载与批处理

实际可复跑的多源清单是 `evidence/live-manifest.json`。每次新下载用新目录：

```powershell
./.venv/Scripts/python.exe -m real_video_agent download-batch evidence/live-manifest.json --out outputs/my-new-batch
./.venv/Scripts/python.exe -m real_video_agent download-batch evidence/live-manifest.json --out outputs/my-new-batch --resume
```

单条、预检和反序：

```powershell
./.venv/Scripts/python.exe -m real_video_agent download-source --url 'https://www.youtube.com/watch?v=dRqHlta6lr8' --page 'https://www.youtube.com/watch?v=dRqHlta6lr8' --author 'European Space Agency, ESA' --out outputs/my-new-item
./.venv/Scripts/python.exe -m real_video_agent download-source --inspect-only --url 'https://www.youtube.com/watch?v=dRqHlta6lr8' --page 'https://www.youtube.com/watch?v=dRqHlta6lr8' --author 'European Space Agency, ESA' --out outputs/my-new-inspection
./.venv/Scripts/python.exe -m real_video_agent download-batch evidence/reverse-manifest.json --out outputs/my-new-reverse --reverse
```

清单是 1–10 个对象的 JSON 数组。每项必填 `url`、`page`、`author`；可选
`title`、`direct`、`max_height`、`max_bytes`、`reuse_permission`、`footage_type`。
`direct` 只用于已在原网页观察到的媒体链接。标准提取默认最佳可用画质；直链记录为
`explicit_direct_asset`，不能声称自动选择了网页上所有编码中最好的一个。

较大候选池先去除完全相同的 URL/页面组合、分为小批次，逐批检查：

```powershell
./.venv/Scripts/python.exe -m real_video_agent download-plan evidence/live-manifest.json --out outputs/my-plan --chunk-size 3
./.venv/Scripts/python.exe -m real_video_agent download-batch outputs/my-plan/batch-000.json --out outputs/my-part-000
./.venv/Scripts/python.exe -m real_video_agent download-report outputs/my-part-000 --out outputs/my-report
```

规划器只处理已筛选清单，不自动检索或执行后续批次。大批量持续运行、全局限流、
跨批次调度和并发锁尚未实现；同一输出目录只能有一个写入进程。

## 证据与失败处理

新记录保存原始页面、候选/提取作者和标题、方法、格式、阶段、大小、时长、分辨率、
SHA-256、`probe.json`、`decode.log` 和 `attempt.json`。无法获得的字段为 `null` / 空数组。

失败分类包含依赖缺失、认证、访问限制、TLS 校验、网络、超时、取消、HTML 错误响应、
残片/时长不符、文件损坏、资源限制及未知提取器错误。HTTP 567/403 只说明观察到访问限制，
不擅自解释为登录、地域或平台永久封锁。

同站认证/限制/DRM 失败会暂停该批后续同主机条目；取消会停止后续条目。
启动下一批之前必须处理尚未解决的限制。`--resume` 只复用来源绑定且哈希一致的成功文件，
并启动未尝试条目；不自动重试失败/取消/不确定项，不是字节级断点续传。
不自动展开播放列表，不绕过 DRM、会员或访问控制，不关闭 TLS 验证，不导出 cookies。

原始提取日志可能含临时签名 CDN 链接，保留本地并由 `.gitignore` 排除。
对外使用 `download-report` 导出的审计报告；人工来源更正使用 `--reviews` 叠加，
不改写原始下载尝试。下载/哈希复用不等于语义审核、听审或使用授权。

## 后续边界

第二轮已接入通用 `episode` 流程：选题证据评分、实时视频检索、社区原帖截图与所附测试视频绑定、无重复区间的逐句选镜、缺素材补搜任务，以及截图/图片慢推和更快的配音节奏。
执行入口与 Agent 工作规则见 [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)，实跑结果与限制见 [第二轮说明](docs/EPISODE_V2.md)。

2026-11-12 新增一分钟端到端实跑：`runs/one-minute-s1/rendered/one-minute-final.mp4`。
运行 `python -m real_video_agent make-minute runs/one-minute-s1 --acquire --voice --free-online`
可复跑已有研究、脚本与镜头计划的下载校验、免费在线配音、字幕、包装、剪辑和成片 QA。
需安装 `.[downloads,minute]`。详细证据、限制与下一步见 [一分钟实跑说明](docs/ONE_MINUTE_POC.md)。
这是 Agent 完成的一条端到端样片，不代表任意关键词无人值守生成已经完成。

用户说明仅非商用：带“禁止转载”的内容仍保留为本地测试与私人分析候选，保留原声明；
后续公开使用单独核对授权。下载阶段未发布内容、未启用付费服务。

原包没有素材、配音模型、账号或密钥。当前 `outputs/` 是本轮另外下载的本地文件。
MeloTTS 接口仍在，未恢复 Kokoro 修改或黄仁勋专用剪辑脚本。
参考视频已做视觉抽样和技术完整性检查，**未完成实际音频听审**。
先解决真实素材覆盖、逐句证据与镜头对应，再做叙事、配音、字幕和剪辑；素材不足就补采或缩短，不能循环凑时长。
# 新模型社区评述 V3

历史 V3 新增发布日期/版本与强弱项证据检查、评论到原测试的绑定、比较画面安全布局和截图摘要自适应换行。参见 [第三条制作与验证记录](docs/EPISODE_V3.md)。以下仅供复现旧流程；新任务使用本文开头按交付范围选择的入口，日期必须重新取当前值。

```powershell
.venv/Scripts/python.exe -m real_video_agent episode begin runs/new-model --keywords "近期模型与社区真实测试" --model-review --as-of-date 2026-11-12
.venv/Scripts/python.exe -m real_video_agent episode next runs/new-model
```

