# OpenMontage / VideoSeek 本机核查

核查日期：2026-11-12（UTC）。这是源代码与最小运行核查，不是完整应用或真实素材检索验收。

## 结论

- OpenMontage 的本地 FFmpeg 工具已在本机实际运行。选取的官方测试 35 passed；另外独立生成、裁切、拼接测试片成功。
- VideoSeek 的核心 Agent API 和时间线导出可以在最小无界面环境导入/调用。选取的官方测试 79 passed / 1 skipped / 3 failed。三项失败均为测试辅助函数直接使用 Windows `cmd /c mklink /J`，Linux 无此命令。
- VideoSeek 存在已复现的 Linux FFmpeg 检测问题，不能声称其 MP4 导出接口已经可用。该版本要求 FFmpeg 文件至少 1 MiB，而本机正常动态链接 FFmpeg 主程序是 366,984 bytes。`ffmpeg -version` 成功，但 VideoSeek 判定失败，`/health` 报 `ffmpeg_available: false`。
- 语义搜索、CLIP 向量建库、真实素材理解、ASR、桌面 GUI 和 NLE 实际导入均未验收。无付费调用、无云媒体上传，无用户源数据修改。

## 官方来源与精确版本

1. OpenMontage：<https://github.com/OpenMontageInc/OpenMontage>
   - 原 calesthio/OpenMontage 地址重定向到上述组织仓库。
   - commit：`fecb9a1e3cc23ef84de30b272059457a427f16f8`
   - commit 时间：2026-11-08T22:23:54-08:00
   - setup.py 包版本 0.1.0。不能用这个长期未变的版本代替 commit pin。
   - LICENSE：GNU AGPLv3。
2. VideoSeek：<https://github.com/6v17/VideoSeek>
   - commit：`ca1093011589e538744872b720747a180343f51e`
   - commit 时间：2026-11-10T12:53:21+08:00
   - 实际 app_meta.py 与 pyproject.toml：1.0.94-beta.1。网页搜索缓存中的 1.0.93-beta.3 已旧。
   - LICENSE：GNU AGPLv3。
   - 不是 jylins/videoseek 的同名 CVPR 研究项目。

未使用搜索结果中的相似名称下载站/非官方桌面二进制包。两个 checkout 的 tracked 文件未修改。

## 环境与安装范围

- Linux x86_64，glibc 2.41；Python 3.12.14；FFmpeg/ffprobe 7.1.5-0+deb13u1；Node 24.22.1。
- 独立测试虚拟环境：`.venv`，启用 system-site-packages。没有更改系统 Python。
- 增加的测试依赖包括 pytest 9.2.0、requests 2.34.2、numpy 2.2.6、opencv-python 4.13.0.92、onnxruntime 1.23.0、ftfy 6.3.1、regex 2026.11.9 及其传递依赖。
- 继承环境实际版本：pydantic 2.13.4、fastapi 0.141.1、uvicorn 0.52.1、httpx 0.28.1、jsonschema 4.26.0、Pillow 13.0.0。因此这是最小兼容性测试，不是 VideoSeek requirements.txt 的完整锁定环境重建。
- 未安装 PySide6、lancedb、faiss-cpu；没有下载 CLIP/SigLIP/Chinese-CLIP 检索权重。VideoSeek 源码仓库本身带约 32.6 MB 的 CAM++/Silero 资源；本次没有运行这些模型。
- ONNX Runtime 实测 providers：AzureExecutionProvider、CPUExecutionProvider；未配置 CUDA/NVIDIA GPU。
- VideoSeek 日志与配置明确落在本核查目录的 appdata 和独立 config 文件。初次直接导入试图写只读 home 的日志目录，改用软件已有 LOCALAPPDATA 配置机制后解决，没有提升权限或改变 home 权限。

## 已运行的官方测试

OpenMontage，35 passed / 1 warning，17.56 秒：

    .venv/bin/python -m pytest -q \
      tests/tools/test_video_trimmer_workspaces.py \
      tests/tools/test_local_concat_quoted_paths.py \
      tests/tools/test_audio_mixer_ducking_timing.py \
      tests/tools/test_subtitle_timestamps.py \
      tests/tools/test_subtitle_escaping.py \
      tests/tools/test_export_bundle.py

工作目录是 OpenMontage checkout。测试包含实际 FFmpeg 静音删除/加速、带引号路径拼接、音频 ducking，并包含 mock 单元测试与字幕/导出契约测试。该仓库 pytest 默认阻断非 loopback 网络；未开启 LIVE API 开关。

日志：`openmontage-test.log`。

VideoSeek，79 passed / 1 skipped / 3 failed / 2 warnings，3.57 秒：

    LOCALAPPDATA=<audit>/appdata \
    VIDEOSEEK_CONFIG_PATH=<audit>/videoseek-test-config.json \
    <audit>/.venv/bin/python -m pytest -q \
      tests/test_fcpxml_export_service.py \
      tests/test_agent_timeline_export.py \
      tests/test_agent_api.py \
      tests/test_export_path_guard.py

失败的三项：

- test_allowed_root_junction_accepts_its_target
- test_junction_into_a_library_is_rejected
- test_junction_out_of_an_allowed_root_is_rejected

确切原因：tests/test_export_path_guard.py 的 `_make_junction` 没有平台判断，硬调用 `cmd /c mklink /J`，在 Linux 得到 FileNotFoundError。另一个 Windows pathurl 测试按预期 skipped。未删除/改写上游测试以制造全绿结果。另行用真实 Linux symlink 进行了三个等价路径安全检查，3/3 通过（库目录绕入拒绝、允许导出目录绕出拒绝、合法 symlink 目标接受）。

日志：`videoseek-final-test.log`、`videoseek-local-api-smoke.log`。

## 独立实际渲染与时间线输出

可重跑：`.venv/bin/python smoke_render.py`。

使用 FFmpeg testsrc2 与正弦音频生成 8 秒合成工程夹具，再调用未修改的 OpenMontage 工具：

- VideoTrimmer：裁切 1–3 秒、5–7 秒。
- VideoStitch：拼接并统一 320×180 / 25fps。
- ffprobe 检查：H.264 + AAC、100 个视频帧、容器 4.033243 秒（音频编码封装尾差），视频时间线 4 秒。
- 解码并查看输出第 1 秒的图像，正常显示测试图样。
- 调用 VideoSeek `export_shot_list_nle_xml` 输出真实两片段 FCP7 XML / FCPXML 1.8，时间码正确引用原素材 1–3 秒、5–7 秒。
- 原素材 SHA256 前后完全一致：70b593038bef2abd3cb92b2d707ec84a5d5f6449a70c4064dd61a090a3bf8d0e。

产物：`smoke-artifacts/openmontage_smoke.mp4`、`videoseek_smoke.xml`、`videoseek_smoke.fcpxml`、`smoke_results.json`、`decoded_frame.png`。

这些是工程测试信号，不能作为“真实素材成片”的演示交付。XML 写出成功不等于已经在 Premiere/Resolve/剪映中打开验收。

## 实际 API 探测

FastAPI TestClient 直接调用未修改的 AgentApiService（进程内 ASGI，不是持久后台服务）：

- GET /api/v1/health → 200，`index_ready: false`。
- GET /api/v1/libraries → 200，空库。
- GET /api/v1/agent-starter → 200。
- POST /api/v1/search → 409，`index_not_ready`，符合缺索引时拒绝搜索的预期。
- 此时 /health 也报告 `ffmpeg_available: false`，原因如下。

## 已复现的 FFmpeg 兼容性问题

源码位置：<https://github.com/6v17/VideoSeek/blob/ca1093011589e538744872b720747a180343f51e/src/infra/ffmpeg_paths.py>

- `_MIN_FFMPEG_BYTES = 1024 * 1024`。
- is_ffmpeg_binary_usable 在检查可执行格式与 `-version` 前先按尺寸拒绝。
- 本机 `/usr/bin/ffmpeg` 为 366,984 bytes，正常 ELF 动态链接程序，已被 OpenMontage 和本核查成功用于真实编码。
- 因此配置为同一绝对路径也仍会被拒绝。
- 未补丁修改上游。建议后续对非 Windows 动态链接安装作专项兼容修复并补回归测试，保留格式与成功执行 `-version` 的校验；或者使用经过验证的受支持构建。不要通过填充二进制、假造版本信息或跳过健康检查掩盖问题。

## 集成建议与未测项

- 首版可用自有编排层控制脚本、镜头计划、证据链、旁白对齐、QC 和 FFmpeg；OpenMontage 为可选择工具后端。
- VideoSeek 是检索/选片/时间线导出层，不是自动旁白成片系统。官方 API 明示不提供实时 ASR、全库剧情推理、自动成片或代跑 VLM 标签。
- VideoSeek 适配器应先检查真实 /health，缺索引/模型时清楚失败；不能用占位分数、文件名关键词或随机镜头伪装语义搜索成功。
- 原料文件、字幕和输出目录应分离；导出只用 API 返回的原始绝对路径，保留源内外时间码。
- 真实素材闭环下一步仍需：权利明确的真实视频与旁白、CLIP/Chinese-CLIP 权重和 Lance 依赖、索引构建、检索召回人工审查、旁白时间码对齐、最终视频逐段视听验收。
- 本次没有运行 make setup / GUI / Remotion / HyperFrames / TTS / WhisperX，也没有为外部付费接口注入凭证。
- 两项目 AGPLv3 不能简单标为 MIT 或无限制闭源依赖。若分发或把修改版作为网络服务提供，需要认真遵守许可证对应源码义务；不同依赖及模型权重许可仍需分别核查。私人本地测试不等于已经完成未来商用分发许可审查。
