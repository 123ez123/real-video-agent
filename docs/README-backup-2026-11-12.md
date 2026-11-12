# 真实素材视频 Agent v0.1

这是可运行的**流程验证版**：先把选题入口、确认、来源读取、中文稿、真实素材、中文配音、逐句选镜头、字幕、渲染和技术质检串起来。不是最终的全自动科技评测系统，也没有宣称达到参考片的制作质量。

## 先看成片

`delivery/从太空看地球-流程预览.mp4` 是本机实际生成的约 26 秒预览，使用 NASA 真实视频，不是图片轮播或 AI 生成画面。原声/原音乐已移除，配上本地 eSpeak 中文合成旁白。画面参考了原片的深色底、米白框、橙色重点及底部中文字幕。

## 运行

要求 Python 3.10+、FFmpeg/ffprobe（含 libx264、AAC、libass）、中文字体 Noto Sans CJK SC。实测平台为 Linux x86_64、Python 3.12、FFmpeg 7.1.5；未在 Windows/macOS 验收。

在解压后的项目根目录运行：

```bash
python3 -m pip install -e .
python3 -m real_video_agent doctor
python3 -m real_video_agent discover --out topics.json
python3 -m real_video_agent search-assets earth --out asset-candidates.json
python3 -m real_video_agent init-demo runs/my-demo
# 先检查 runs/my-demo/project.json，再明确确认这个演示选题
python3 -m real_video_agent approve runs/my-demo --topic-id earth-demo
python3 -m real_video_agent run runs/my-demo
```

成片在 `runs/my-demo/output/preview.mp4`。输出还包括来源记录、逐句镜头计划、ASS/SRT 字幕、CREDITS、逐阶段测试记录和 QA 报告。

离线复跑：首次安装依赖后，将 init-demo 换成 `init-demo runs/offline-demo --offline`。它使用包内 NASA 来源快照及已下载的真实视频，不联网、不调用付费 API；报告会明确标记来源为 offline-fixture，不会伪装为实时研究。

运行测试：

```bash
python3 -m unittest discover -s tests -v
```

可直接由 Codex 运行上述命令或导入 `real_video_agent.core.pipeline`。这是 CLI/文件协议，不是已经注册到 Codex 的常驻 MCP 服务。

## 每个接口现在到底做了什么

| 阶段 | 当前实现及实测边界 |
|---|---|
| 选题采集 | RSS/Atom 读取已联网实测 NASA feed；本次返回 10 条候选。Demo 使用指定 NASA 影像页作为来源目录，自动核对标题。没有热点评分/竞争分析。 |
| 选题确认 | 必须显式 approve；修改项目、素材清单、已有素材或离线来源后必须重新确认。演示选题是开发测试，不是替用户决定正式账号选题。 |
| 资料研究 | HTTPS 实际获取来源页，存检索时间、URL、SHA256、文本；不是有搜索规划的深度研究，也不保证引用能证明每个论断。 |
| 中文口播 | Demo 自动把经过审阅的素材标题/标签填入中文模板，属于真实执行的确定性生成，**不是大模型生成测试**。另有人工审稿和 OpenAI JSON 写稿接口。 |
| 素材检索/下载 | NASA 搜索 API 已联网实测，候选保留来源和待审核状态。两段演示素材完成来源/许可检查并下载裁切。候选不会未经审核自动进入成片。 |
| 中文配音 | eSpeak NG 本地中文合成已实际运行，不是静音占位；音色机械，只用于跑通。OpenAI TTS/逐句录音入口已编写，云接口未实测。 |
| 逐句配镜头 | 对人工核对的中英文标签打分，保留命中依据，缺相关素材直接失败；不是 CLIP/VLM 视觉理解。素材不足时可循环，时间线明确标记 looped。 |
| 字幕/包装 | 根据每句音频时长排字幕，较长句按字数分配显示时间；不是逐词强制对齐。保留画面比例、不盲裁文档/演示内容。 |
| 渲染/质检 | FFmpeg 真正输出 H.264/AAC MP4；验证全片解码、音轨、时长、字幕范围、音量、来源等。技术通过不代表发音、事实、语义/版权已全面验收。 |
| 发布 | 完全没有自动上传/发帖功能。所有结果只是本地预览。 |

**没有静默 mock fallback**：缺 key、缺素材、未确认、缺索引或质量失败会明确报错。离线快照和模板会记入 manifest。

## 换成自己的项目

复制演示 `project.json`，修改 topic、sources、素材清单和脚本后重新确认。

- `sources`：每条需安全 `id`、`title`、公开 HTTPS `url`。网页只当数据，不会执行网页中的指令。
- `assets_file`：清单中的素材必须放在项目安装目录下。每条需唯一 ID、local_file、creator、source_url、license_url、license、非空 tags，且 `rights_reviewed` 必须是布尔 `true`。这个标记需要真实权利审查，不能把互联网可下载当授权。
- 支持的许可标签为 public-domain、CC0-1.0、CC-BY-3.0/4.0、user-owned。不同许可仍需履行具体署名/商用/地域等要求。
- `script_provider: reviewed-file` 配合 `script.sentences`，每句有 id、text、source_ids 和 keywords。每句必须引用已有来源，但机器检查目前只核对引用 ID，不验证论断真伪。
- `tts_provider: recorded` 配合 recorded_audio 字典，可使用自己逐句录制的 WAV/MP3。
- 大模型：将 script_provider 或 tts_provider 改成 openai，并在本机环境变量配置 OPENAI_API_KEY。命令必须额外传 `--allow-paid` 才会发起计费接口调用。**本次没有配置/使用 key，未验证实际模型返回、音色与费用。没有实现自动预算上限，请勿无人值守大量运行。** 不要把密钥写进配置或发到聊天里。
- 换电脑/路径后，请重新 approve。确认文件包含本地输入指纹，不建议复用打包的旧确认记录。

## OpenMontage / VideoSeek

当前成片是自有编排层 + FFmpeg，不是把二者整套产品运行成功。

- OpenMontage：实际运行部分官方工具及测试，35 项通过；真实合成工程夹具裁切/拼接成功。未跑完整 documentary/Remotion 工作流。
- VideoSeek：79 项官方选定测试通过，1 项跳过，3 项因 Windows 专用测试命令在 Linux 失败；另有 Linux symlink 检查。检索模型/索引未安装建好，完整语义搜索未测。
- 已复现 VideoSeek 当前版本将小于 1 MiB 的合法 Linux FFmpeg 二进制误判不可用。不能宣称其 MP4 导出接口已可用。
- `adapters.py` 提供可选本机 VideoSeek health/search 与字段转换/权利过滤，契约测试和模拟 HTTP 测试不代表真实模型检索。它尚未接到默认 pipeline 的镜头选择分支。
- 两项目当前为 AGPL-3.0。本包未复制其运行源码、未把它们作为静默依赖；未来打包/修改/部署应单独审查许可义务。

详见 `docs/official-framework-tests.md`。这优先保住可运行主链路，没有让框架安装阻塞首个预览。

## 权利、隐私和已知限制

NASA 样片来源为 https://svs.gsfc.nasa.gov/11474/ ，使用指南为 https://www.nasa.gov/nasa-brand-center/images-and-media/ 。本次使用 NASA/JSC 真实影像片段并去除原音乐。public-domain 指美国政府作品一般不受美国版权保护，不等于 CC0，不意味着全球所有用途均无约束；没有 NASA 背书。原片仅作为风格参考，未复制其画面或音乐进交付片。

本包不含密钥、账号、用户原片或付费调用。预览是 AI 合成旁白，片内有标注。运行云接口会把稿件/来源摘录发给对应服务，需要按自己的内容和授权审查。

未完成：通用科技选题深度研究/事实核验、网页与真实产品录屏采集、自然中文声线、ASR 逐词对齐、视觉语义检索、智能分屏与动画、完整八分钟制作质量、断点续跑/并发队列、UI、多平台部署、自动发布。当前重跑会重新执行所有阶段，并覆盖该项目的 output。

下载安全检查拒绝本机/私网 URL、外部非 HTTPS 跳转和素材路径越界。但它不是对抗不可信多租户输入的完整网络沙箱，不应直接做成公开上传服务。下载派生素材会核对原文件与产物哈希，跨 FFmpeg 版本重新编码若不同会要求重新审阅指纹。

## 真实模型演示素材的接口与边界

新增统一 CLI 入口：`search-footage`、`acquire-footage`、`trace-source`、`validate-provenance`。前两项仅为 Commons 主题素材发现/下载，不能代替真实模型演示。后两项用于原始来源元数据和人工证据结构检查，不证明作者身份或画面真实性。完整说明与 PAN2 专用脚本边界见 [复用流程审计](docs/reusable-demo-pipeline-audit.md)。

通用官方直接视频流程现已加入：`discover-official` → `acquire-official` → `review-official` → `render-demo`，见 [官方模型演示工作流](docs/official-demo-workflow.md)。需要人工来源/片段审阅和准备中文稿/音频，不代表 X 或任意官网的全自动制作。
