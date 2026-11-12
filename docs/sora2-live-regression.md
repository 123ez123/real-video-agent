# Sora 2：第二个模型的通用流程实测

本例用于验证 PAN 2 专项之外的可复用工作流，不是最新新闻或独立模型测评。来源为 OpenAI 2025 年 9 月 30 日的 Sora 2 发布页：https://openai.com/index/sora-2/ 。页面目前注明 Sora 产品已于 2026 年 4 月 26 日停止提供。

## 实际执行

在项目根目录执行的步骤：

```bash
python -m real_video_agent discover-official https://openai.com/index/sora-2/ runs/sora2-generalized --model 'Sora 2' --media-host openaiassets.blob.core.windows.net
python -m real_video_agent acquire-official runs/sora2-generalized --candidate b30013f6331ae045 --candidate 5f0f3edddf88b2a2
python -m real_video_agent review-official runs/sora2-generalized runs/sora2-generalized/human-review.json
# 此命令使用已安装 sherpa-onnx、soundfile、numpy 的 Python 环境，以及已下载的 MeloTTS 中英模型目录。
python -m real_video_agent prepare-demo-voice runs/sora2-generalized --model-dir /YOUR/LOCAL/vits-melo-tts-zh_en
python -m real_video_agent render-demo runs/sora2-generalized
```

- 通用提取器读取 438415 字节的实际官网页面，提取 30 个候选媒体链接。候选可能包括比较片或其它型号，不能未经审核使用。
- 下载两条原始 MP4，分别为头顶猫的滑冰场景、桨板后空翻场景，均为约 10.1 秒。下载器记录重定向后地址、时间、大小和 SHA256。
- 人工检查官方来源、页面文本和各视频的抽样画面，创建 human-review.json；不是自动语义鉴定，也没有完整逐帧观看或独立运行 Sora。
- 通用配音适配器读取 demo-script.json，使用本地开源 MeloTTS 逐短句合成，按实际音频时长生成 demo-plan.json 字幕。不会自动写稿，不联网调用配音 API。
- 通用渲染器读取审核后的素材登记和剪辑计划，每段使用原速 0–10 秒，保留原视频画面，移除源音轨，加入中文口播与来源性质标签。

## 尚需人工与未实现部分

从热点或模型名搜索到可信官方页面、判断页面中哪些素材属于哪个模型、口播写作和画面语义审核仍由助手完成。审核导入器检查声明和文件绑定，不证明声明真实。当前不支持 X、登录后播放器、动态 JavaScript 素材抽取、DRM 或完整自动事实核验。

未做主观听感评审，音频技术指标不能证明所有发音正确或音色自然。公开可下载不等于获得商用或再发布许可；本例只制作私下审阅样片，未公开发布。

## 本次结果

通用 CLI 已完成两条视频的发现、下载、导入人工审核、逐句配音与剪辑。成片 20.021 秒、1280×720、H.264/AAC，全片解码无错误；抽样画面检查字幕及叙述对应。第一遍成片响度 −16.0 LUFS、真峰值 −1.5 dBFS，最终重跑另保留质检记录。完整测试为 285 通过、3 项可选本地语义模型测试跳过、83 个子测试通过；编译检查通过。

尝试用同一发现入口读取 IFM PAN 2 页面时遇到 DNS lookup failed: ifm.ai，在下载前停止；没有扩大信任域名或规避限制。已知官网地址的跨站下载适配仍受当前网络环境影响，不能据 Sora 2 一站实测宣称任意官网均可用。
