# 真实素材视频 Agent：源码恢复与下载模块整合包

本包恢复了 **2026-11-12 07:32 保存的核心 Agent 源码**，并整合本次最新下载 skill。不是所有后来成片代码的完整快照，也不是已完全自动化的成片系统。

## 内容与明确边界

- `real_video_agent/`：素材检索、来源记录、人工审核、配音接口、字幕和 FFmpeg 渲染等核心模块。
- `skills/download-source-video/`：最新单条/批量下载、元数据预检、显式画质、校验及可恢复批次。
- `tests/`：恢复的核心测试；下载回归测试位于 skill 的 scripts 中。
- **不含**下载视频、配音模型、已生成成片、私有日志、账号、密钥或浏览器 cookies。
- 原备份没有 `examples/` 素材，因此不要照历史文档直接运行旧的 `init-demo --offline`；需要自行提供并审核素材。
- 配音模块是备份中的 MeloTTS 版本。后来工作区里的 Kokoro 更新及黄仁勋定制剪辑脚本未包含，不能声称已恢复这些更新。
- 不自动发布视频，不把技术检查当事实审核、听审或转载授权。

## 安装与检查

实测 Linux / Python 3.12，需要 FFmpeg、ffprobe；视频字幕需要中文字体。现代 YouTube 提取还需要受支持的 JS 运行时，本次使用现有 Node 24。Windows/macOS 未验证。

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[downloads,test]"
.venv/bin/python -m real_video_agent --help
.venv/bin/python -m real_video_agent download-doctor
.venv/bin/python -m pytest -q
.venv/bin/python skills/download-source-video/scripts/test_workflow.py
```

可选本地配音依赖使用 `.[local-voice]`，模型文件必须另外获得并按模块要求配置；本次没有复跑模型推理。付费云接口仍需明确授权，不能把密钥写入项目文件。

## 下载入口

先阅读 `skills/download-source-video/SKILL.md`，确认原始页面、作者与使用范围。以下占位符需替换为实际来源；每次单条尝试使用新目录。

```sh
.venv/bin/python -m real_video_agent download-source --url 原始视频URL --page 原始页面URL --author 作者 --out outputs/item-001
.venv/bin/python -m real_video_agent download-source --inspect-only --url 原始视频URL --page 原始页面URL --author 作者 --out outputs/inspect-001
.venv/bin/python -m real_video_agent download-batch manifest.json --out outputs/batch-001
.venv/bin/python -m real_video_agent download-batch manifest.json --out outputs/batch-001 --resume
```

Manifest 是含 `url`、`page`、`author` 的 1–10 条记录数组；观察到的直接媒体链接可加 `direct: true`。可选 `max_height`、`max_bytes`；`--reverse` 明确反序。下载成功不自动进入剪辑，仍需人工审核场景、权利和台词对应。

## 当前渠道实测状态

- X：公开 NASA 样本下载及完整解码成功，不保证任意帖子。
- 官方网站：NVIDIA 单条及 OpenAI 多条批量成功。
- YouTube：元数据可解析，测试媒体端点返回 HTML `Site Unavailable`，未打通。
- B站：测试样本元数据可解析，媒体 HTTP 567，未打通。

不存在代理轮换、cookies 提取或关闭证书检查的自动绕过。完整播放列表自动展开、Drive 递归、字节级断点续传尚未实现。批次恢复仅复用来源和哈希均一致的已验证文件，不自动重试失败/取消项。

## 验证与历史文档

本次恢复后核心测试为 **288 passed、3 skipped、83 subtests passed**；下载独立回归 **3 passed**。这些不代表完整真实成片/自然配音已再次验收。最终打包验证见 `PACKAGE_VALIDATION.json`。

`docs/README-backup-2026-11-12.md` 和其他历史文档保留当时设计与试验说明，其中引用的素材、模型、机器路径及实验结果不一定包含在此包中；以本 README 和当前测试报告为准。
