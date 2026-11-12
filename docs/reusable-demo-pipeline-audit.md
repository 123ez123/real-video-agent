# 可复用真实模型演示流程：实现边界

以下为初始审计记录。后续已补充通用静态官网直接视频提取、下载、人工证据导入及新口播渲染入口，当前用法见 [官方模型演示工作流](official-demo-workflow.md)。不再仅限 PAN2 专用脚本；X 适配、自动语义和版权验证仍未实现。

当前不是从任意 AI 新闻自动完成 X/官网检索、下载、事实核验和成片的全自动 Agent。

## 已有可复用接口

- `python -m real_video_agent search-footage reviewed-captions.json candidates.json --expand`：仅针对内置四类主题查 Commons。结果是待审候选，不证明是某个 AI 模型的输出。
- `python -m real_video_agent acquire-footage candidates.json downloads`：限定 Commons、大小、时长和尺寸，保存下载哈希、动态区间和联系表。动态检测不是语义审核或版权许可。
- `python -m real_video_agent trace-source 'https://www.youtube.com/watch?v=VIDEO_ID' --model MODEL --creator CREATOR --works '{"work":["alias"]}' --out source.json`：核对公开视频 ID、作者显示名、标题模型版本和描述中的作品名。不是加密认证的作者身份，也不能证明屏幕中的每一帧出自模型；不绕过播放限制。
- `python -m real_video_agent validate-provenance assets.json --model MODEL`：检查人工审核证据结构、精确版本、HTTPS 来源地址和 SHA256 格式。此命令不下载文件、不校验实际文件字节，也不替代证据真实性审查。
- `python -m real_video_agent.reference_montage PROJECT`：已有的原音重剪流程；设置 required_model 后禁止主题素材兜底，并核对最终素材文件哈希。它保留参考音频，不能冒充新写稿/新配音流程。
- `python -m real_video_agent render-news PROJECT`：另一个新闻项目渲染入口，输入协议与原音重剪不同，不可直接互换。

## 实际模型案例仍需完成的步骤

1. 找到原作者或官方发布页面，并保存能够指向具体模型版本和作品的原始证据。
2. 用允许的来源获取真实视频，记录原视频和处理后素材的哈希及裁切关系。不能使用参考片画面、库存素材或仅主题类似的视频冒充模型结果。
3. 检查具体时间段画面和中文口播逐项对应，人工记录审核人与证据引用。公开可下载不等于获得发布许可。
4. 明确选择新口播项目或参考原音重剪项目，分别完成字幕、发音、技术和视觉审核。

初始审计时尚无通用 X/官方站点视频适配器、自动原创作者认证、跨站搜索规划、逐论断视觉事实验证或通用的下载到新口播项目转换器。

本次修复：模型证据拒绝畸形哈希和 URL；已知下载缓存必须与请求媒体 URL 一致，不能把不同转码默认为同一下载；原音重剪缓存绑定素材路径与实际字节哈希，旧版无哈希记录重新渲染。转码映射若确有必要，未来应使用显式输入/输出血缘记录，而不是放宽 URL 检查。

## 本次 PAN2 成片的单独边界

`runs/pan2-demo/render_demo.py`（v1）和 `render_timed_demo.py`（v2）是该选题专用脚本，不是上述通用 CLI 的端到端执行结果。两者读取手工建立的 narration JSON 与本地源视频 manifest，按人工指定的 source_start 剪辑并搭配已有中文音频。v2 使用 voice_spans 定时字幕，v1 按文本长度分配字幕。两者未调用 model_provenance 校验器；下载来源断言、画面片段和口播内容对应关系依赖另行人工审查，没有自动语义验证。本次复用流程审计未修改或执行这两个脚本，也未独立验收 PAN2 成片。
