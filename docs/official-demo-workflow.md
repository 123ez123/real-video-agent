# 官方模型演示：可复用的下载、审阅和剪辑流程

这是从调用者提供的官网页面 URL 开始，到本地预览的文件/CLI 工作流，不是跨网页自动寻找选题和官方来源，也不是全自动选题或模型真实性鉴定。适用于公开 HTTPS 页面中直接出现的 MP4/WebM/MOV/M4V 链接，包括 video/source 标签、链接、OG video 和静态 JSON 中转义的媒体地址。不执行网页脚本，不解密播放器，不登录，不绕过访问限制；目前没有 X 适配器。

## 1. 提取候选并保存来源

```bash
python -m real_video_agent discover-official \
  https://openai.com/index/sora-2/ runs/my-official-demo \
  --model 'Sora 2' --media-host openaiassets.blob.core.windows.net
```

默认只允许页面自身域名。额外媒体 CDN 域名需逐个通过 `--media-host` 明确指定，不支持通配符。页面重定向只能留在原页面域名；媒体每一步重定向必须仍在允许域名中。拒绝非 HTTPS、凭据、非常规端口及解析出的私有/保留 IP。页面上限 5 MB。

输出 `source-page.html` 原始快照和 `discovery.json`，包含检索时间、HTTP 状态、最终 URL、字节数、SHA256、候选链接和稳定 ID。`--model` 只是请求者提供的标签，提取器不会认定页面官方身份或视频属于该模型。页面源码可能包含旧型号、比较片或页面其它视频，候选不能直接作为有效案例。

## 2. 下载明确选择的候选

```bash
python -m real_video_agent acquire-official runs/my-official-demo \
  --candidate CANDIDATE_ID --max-bytes 100000000
```

每次最多三个不重复候选，每个最多 100 MB，单次媒体请求设 90 秒读超时及流式循环用时检查。不是严格的总作业墙钟超时。会检查媒体文件头及 ffprobe 结果：1–1800 秒、160–7680 像素宽、90–4320 像素高。下载后的文件、哈希、来源和尺寸/时长写入 `acquisition.json`。每个成功下载立即保存记录；后续失败不抹掉已成功条目。重跑会验证已有文件的哈希并复用，不会静默替换改变的文件。

采集前会核对原始页面快照，采集后禁止在原目录重新发现另一页，避免把旧素材归到新来源。使用新目录开始新选题。

## 3. 人工核对来源及具体画面，导入审阅

检查原始发布主体、完整模型版本、页面证据、实际视频以及准确的源时间段。不要仅凭 URL、标题、关键词或视觉相似度认定是模型作品。下面是 review.json 的结构模板，哈希、作者和引文须替换为实际审阅结果：

```json
{
  "reviews": [{
    "candidate_id": "CANDIDATE_ID",
    "page_sha256": "PAGE_SHA256",
    "model_provenance": {
      "model": "Sora 2",
      "creator": "ACTUAL_CREATOR",
      "primary_source_url": "https://openai.com/index/sora-2/",
      "work": "SPECIFIC_WORK",
      "evidence_quote": "ACTUAL_RELEVANT_SOURCE_QUOTE",
      "evidence_source_url": "https://openai.com/index/sora-2/",
      "reviewer": "REVIEWER",
      "source_video_sha256": "DOWNLOADED_VIDEO_SHA256",
      "asset_sha256": "DOWNLOADED_VIDEO_SHA256",
      "source_identity_reviewed": true,
      "on_screen_result_reviewed": true,
      "evidence_type": "original-creator-demonstration",
      "is_illustrative_substitute": false
    },
    "reviewed_ranges": [{"start": 0, "end": 5, "description": "ACTUAL_OBSERVED_SCENE"}]
  }]
}
```

```bash
python -m real_video_agent review-official runs/my-official-demo review.json
```

这一步只验证人工断言结构及其与页面、下载文件的哈希绑定，精确模型名及时间范围。不会自动读取引文并证明其真实性，也不会自动判定画面和口播是否匹配。当前仅接收原下载视频，两个媒体哈希必须相同；若需预处理/转码，不能伪装成原始文件。输出 `reviewed-assets.json`，保留逐段审核范围和描述。公开可下载不等于取得发布权；此流程始终不授予发布权限。

## 4. 新中文口播和剪辑

同目录放置 `demo-plan.json` 和准备好的本地中文音频，使用 `render-demo`（详见该模块及回归样例）。计划包含 model、segments；每段引用审阅后的 asset_id、source_start、duration、audio_file、label、review_note、narration_scene_reviewed: true 以及带 start/end/text 的 captions 字幕。渲染器检查输入证据链、素材哈希、模型和所用源时间段必须位于已审范围内，再生成预览。新配音制作和逐句视觉/事实判断仍需准备和审核，不会从模型名自动生成可信中文稿。

```bash
python -m real_video_agent render-demo runs/my-official-demo
```

## 已实测与适用限制

- Sora 2 历史发布页已通过此通用发现入口实时获取，438415 字节，并提取 30 个直接媒体候选，包括转义 JSON 和含空格文件名。
- 此页面目前带有 Sora 停用告知，应作为历史回归样例，不作为当前新品新闻。
- 离线测试覆盖候选提取、边界、重定向约束、缓存/页面篡改、证据绑定、审核范围与 CLI。模拟下载测试不是实际网站/语义验收。
- DNS 仅在 HTTPS 代理中可用时，现有 URL 校验器只为固定公共服务域名提供兼容。新增支持 OpenAI 的这两个确切域名；其它域名解析失败会报错，不自动扩大信任列表。
- 所有网络检查是本地工具的防误用措施，不是抵御恶意多租户输入或 DNS 重绑定的完整网络沙箱。

## 可选：通过现有本地语音环境准备中文配音

如果已有安装 sherpa-onnx、numpy、soundfile 的 Python 虚拟环境，以及本地 MeloTTS 模型，可复用以下命令。工具不会安装软件、下载模型、访问云配音或产生 API 费用；也不会自动改稿。

先写 `demo-script.json`：与 demo-plan 的 model/segments 结构相同，各段保留 asset_id、source_start、duration、label、review_note、narration_scene_reviewed 等审阅字段，用 `texts` 字符串数组列出短句，不需要提前写 audio_file 和 captions。

```bash
/path/to/existing-tts-venv/bin/python -m real_video_agent prepare-demo-voice \
  runs/my-official-demo --model-dir /path/to/existing-melotts-model
/path/to/existing-tts-venv/bin/python -m real_video_agent render-demo runs/my-official-demo
```

在项目仓库根目录运行，或确保该虚拟环境已经能导入 real_video_agent。模型目录必须已有 model.onnx、lexicon.txt、tokens.txt、dict、date.fst、number.fst、phone.fst。

工具逐短句合成、去掉过长首尾静音、插入短间隔，再根据目标片段长度进行有限调速，写出 voice/*.wav 和 demo-plan.json。字幕时间来自每句生成音频的测量边界，不是 ASR 对齐。若口播太长需要超过 1.35 倍调速，会报错并要求缩短稿件，不能截断尾句。空白、非有限、静音或采样率变化的输出会失败。

生成成功仍需实际听读检查自然度、发音和字幕同步；返回 subjective_listening_verified 为 false，不会把技术完成当作听感验收。现有配音和计划会重建，应在需要保留旧版时使用新的项目目录。

追加兼容性检查：同一 discover-official 入口尝试 ifm.ai/blog/pan2/，在本环境 URL 安全检查阶段因 DNS lookup failed: ifm.ai 中止；未获取页面或下载视频，未扩大 DNS 兼容名单。该站的通用提取尚未通过此现场测试。
