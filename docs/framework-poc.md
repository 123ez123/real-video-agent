> 更新：以下为早期接口契约检查。随后已完成独立的固定版本源码及部分原生运行测试，最新证据与边界以 `official-framework-tests.md` 为准。该报告没有证明完整语义检索或原生自动成片通过。

# OpenMontage / VideoSeek 集成验证报告

验证日期：2026-11-12。环境：当前 Linux x86_64 云工作区，不是用户电脑。

## 结论和验收边界

- 已完成官方仓库与文档核对，以及本地执行的 **文档数据契约 PoC**。
- **未安装、未启动、未执行任一框架的实际生产流程。** 不能将这份报告称为 OpenMontage 成片测试或 VideoSeek 语义检索测试通过。
- 推荐主程序先提供独立、可测的 Python 编排与 FFmpeg 渲染；VideoSeek 作为可选检索后端，OpenMontage 作为独立的后续集成。独立程序不是这两个项目的已验证替代品。
- 两个项目标示 AGPL-3.0。若复制或修改其代码，或将派生软件作为网络服务提供，应另行评估许可证义务；这里没有复制其执行代码到应用。

## 核实的官方来源

1. OpenMontage：<https://github.com/OpenMontageInc/OpenMontage>
2. documentary-montage 清单：<https://github.com/OpenMontageInc/OpenMontage/blob/main/pipeline_defs/documentary-montage.yaml>
3. registry：<https://github.com/OpenMontageInc/OpenMontage/blob/main/tools/tool_registry.py>
4. 依赖：<https://github.com/OpenMontageInc/OpenMontage/blob/main/requirements.txt>
5. VideoSeek：<https://github.com/6v17/VideoSeek>
6. Agent API：<https://github.com/6v17/VideoSeek/blob/master/docs/for-agents.md>
7. 安装与模型：<https://github.com/6v17/VideoSeek/blob/master/docs/quickstart.md>
8. 依赖：<https://github.com/6v17/VideoSeek/blob/master/requirements.txt>

以上是浮动分支的观察结果，未取得固定 commit：GitHub tree API 返回 HTTP 403。部分网页目录读取也被限制，未绕过该限制。通过可用的公开 raw 文档地址读取了上述文件。执行前应固定版本并复核依赖，不能假设未来主分支保持兼容。

## 已实际执行的检查

1. 检查系统：Python 3.12.14、Linux x86_64；`ffmpeg`、`ffprobe` 在 `/usr/bin`；未找到 `nvidia-smi` 命令。这不等于证明物理环境一定没有 GPU。
2. 仅检查模块存在性，未安装/导入框架执行代码：`yaml`、`jsonschema` 可用；`onnxruntime`、`PySide6`、`lancedb`、`torch`、`transformers` 不存在。
3. GET `http://127.0.0.1:8765/api/v1/health`：连接被拒绝。本工作区没有可供集成测试的 VideoSeek API 实例。
4. 下载并只读分析官方 README、依赖、VideoSeek Agent API/quickstart、OpenMontage pipeline YAML 与 registry 源文件。没有执行项目安装脚本或下载的 Python 文件。
5. 用系统现有 PyYAML 的 `safe_load` 解析 OpenMontage YAML，断言 pipeline 名、五个阶段顺序、compose 所需的 `video_compose`。**通过**。
6. 从官方 VideoSeek 文档中实际提取并解析 `/search` 的 JSON 响应例子，运行自己写的转换断言：保留 `video_path` 原值；`start_sec=619.5`、`end_sec=625.5` 转换成 6 秒片段；保留 score；将结束时间改成起始时间后正确拒绝零时长。**通过**。此测试只证明文档字段理解正确，不是在线检索，也不是应用适配器的全量测试。

测试输出：

```text
LOCAL_API_UNAVAILABLE URLError <urlopen error [Errno 111] Connection refused>
FIXTURE_ONLY_PASS {"source_path": "D:/lib/ep01.mp4", "source_start": 619.5,
"source_end": 625.5, "duration": 6.0, "score": 0.87}
MANIFEST_PARSE_PASS beta 5
```

该 fixture 中的 Windows 路径只是官方示例，未尝试打开，也不代表真实素材已经存在。

## VideoSeek：建议的集成契约

- 默认 API：`http://127.0.0.1:8765/api/v1`。应用必须正在运行，并已启用本机 Agent API。
- 开始先 GET `/health`，检查 `index_ready`、相应 `capabilities`、模型与索引状态。不要把 API 连通误判为索引已就绪。
- GET `/libraries`、`/videos` 获取真实库和素材路径；不要根据文件显示名拼接路径。
- POST `/search` 输入可为 `{ "query": "城市街道", "query_type": "text", "mode": "chunk", "top_k": 5 }`，生产使用时还应限定来源于 API 的 scope。
- 响应读取 `hits[].video_path`、`start_sec`、`end_sec`、`score`。不能假定字段名为 start/end，也不能把 score 当已校准的语义正确率。
- 错误应区分 HTTP 409 `index_not_ready`、503 `engine_busy`、422 执行错误与连接失败；有限退避，不无限重试。
- 单次搜索与 batch 响应结构不同。batch 要检查每个 result 和可选 export 的状态，不能只检查 HTTP 200。
- `/frames/extract/batch` 可按命中时间抽图核验。纯文本相似度不足以保证画面与解说相符。
- `/export/manifest` 的自定义片段使用 `items[]`；`sources[]` 则接收 batch 的完整结果，不可混用。
- 不向素材库根目录写导出文件。源文件路径必须保持不变；不要自动把远端/Windows 路径改写成本地路径。
- 文档提供 `python -m src.web.mcp_server`，但它只是 HTTP 转发，不会独立运行检索引擎。本次未执行。

### 运行条件

Windows 10/11 是推荐环境，不是硬性唯一环境。官方 requirements 在非 Windows 上选择 CPU `onnxruntime`；因此不能声称 Linux/CPU 无法运行。实际仍需 Qt、Lance、ONNX 模型资源与索引。默认 CLIP 模型至少需要 `clip_visual.onnx`、`clip_text.onnx` 和 BPE 词表；当前未取得这些运行资源。中文检索需要选择适合中文的模型/profile 并重新建索引，不能只因为 API 接受中文就认定中文检索质量合格。

本地检索不必有付费 API key。开启 cloud embedding 才会将帧与查询发送到所配置服务，这属于另外的配置和数据分享范围。VideoSeek API 主要提供检索、抽帧和导出，不承诺整段剧情理解、中文旁白或自动成片。

## OpenMontage：建议的集成边界

官方 documentary-montage 清单标记 **beta**，阶段为 idea → scene_plan → assets → edit → compose。它是面向 agent 的生产编排，不是已核实存在的单一 `render(project.json)` CLI。

- 素材阶段有标准 `corpus_builder` + `clip_search` 路径，也有 `direct_clip_search` 快速路径。后者并不等同于本地模型语义索引。
- 清单要求为素材保留 provider、original_url、license。开放网站里的视频仍须逐条核实复用许可；不能把平台名称当授权证明。
- 官方 README 的 registry discovery 入口是 `from tools.tool_registry import registry; registry.discover()`，然后查询 support envelope/provider menu。本次只查看源码，没有执行 discovery。
- 当前 documentary compose 明确依赖 Remotion 的 end-tag 合成。只用本程序 FFmpeg 生成 MP4，不能宣称跑通其原生 compose。
- README 要求 Python 3.10+、FFmpeg；完整默认安装还包含 Node/Remotion/npm 与 TTS 组件。生成服务、素材平台、旁白服务是否需要 key 取决于 provider；无 key 并不必然阻止所有路径。
- 官方提供免费/开放素材与本地 TTS 路径，但中文声线资源、语音自然度、字幕对齐仍需另测。

本次没有运行从该仓库取得的软件。对于未核实来源信誉的软件，执行需要具体批准；这里没有把用户的一般“开始测试”扩张为绕过该要求的权限。当前不是某个安装操作被拒绝后失败，而是没有发起该执行步骤，也没有产生框架成片。

## 真正框架 PoC 的下一步验收

1. 明确可执行的固定版本与安装范围，准备隔离环境；安装前检查依赖和脚本。
2. 使用用户授权或明确可复用的 2–3 段真实运动视频，记录许可、原始链接与校验值。测试图/色块只能验证渲染管线，不算真实素材验收。
3. VideoSeek：启动、导入本地模型、同步这些素材、确认索引就绪、运行中文查询、人工核对命中帧、核验导出时间段。记录延迟与 CPU/内存表现。
4. OpenMontage：确认 registry 实际能力，走原生 documentary stages，保留对应制品，并执行其原生 compose/ffprobe 检查。若不用该流程，报告应明确只做自有编排。
5. 加入中文旁白并实际听音，核验人声存在、发音、时长、字幕边界及音画语义；不以音轨非零或静态帧代替质量验收。

在以上验收完成前，将 OpenMontage 与 VideoSeek 的运行状态标为 **未完成集成验证**。

## 观察文件指纹

用于识别本次读取的浮动文档内容，不是供应链安全背书：

- OpenMontage documentary YAML SHA-256：`7323f6994a2059989dab4dd357b925d4e1e890a99fe511002a8f640ffd9a5b1d`
- VideoSeek Agent API 文档 SHA-256：`1ac5ce9d8195888d5169583d74c48134d97c650f325e65a8071bf48256b322eb`
