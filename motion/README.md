# 章节动画组件

在本目录运行 `npm ci` 安装锁定依赖，`npm run check` 检查类型，`npm run studio` 启动本地预览。

生产调用入口为 `real_video_agent.chapter_motion.render_title`；它读取标题、序号、副标题、时长与品牌参数，按帧生成动画，再归一到现有 FFmpeg 中间片的编码格式与时间基。不要直接把未经归一的 Remotion 文件拼入旧时间线。

本轮为本地测试渲染，不传许可密钥，使用 `--is-production=false`。将来改变实际部署或用途时应核对当时的 Remotion 许可要求；本轮不代表任何付费服务已开通。

项目本机的官方辅助 Skills 来自 `https://github.com/remotion-dev/skills`，固定提交 `7e541aa4d7361dfaca0780a565a47307eb7bdfbb` 的 `skills/remotion-best-practices` 和 `skills/remotion-render`，安装到 `.agents/skills/`。第三方指南没有复制进源码仓库，动画运行不依赖该目录，也未声称 Codex 桌面插件已连接。

组件是 React/Remotion 分层动画，序号平移、大标题遮罩入场、强调线展开、副标题渐入、退场擦拭由帧号驱动，不使用实时 CSS 动画时钟。

完整编排和最小验证方法见 `../docs/chapter-motion.md`。

## EZ 介绍包装

`EzIntroPreview` 带深色背景，用于预览。`EzIntroOverlay` 输出透明动画，可叠到正在播放的镜头上。两个入口共用 `EzIntro.tsx` 中的头像、文字和动效。默认时长 3.4 秒，画幅 1920×1080，30 fps。亮绿色圆形图标用于占位。

在 Remotion Studio 选择对应合成即可预览。通过 `--props` 传入 JSON 文件，设置 `durationSeconds` 和 `avatarSrc`。本机照片可通过数据 URI 传入，组件会居中裁成圆形。下例把本地照片写入渲染参数。替换 `$avatarPath` 和输出路径即可复用。

```powershell
$avatarPath = 'D:/media/ez-avatar.jpg'
$avatarData = [Convert]::ToBase64String([IO.File]::ReadAllBytes($avatarPath))
@{ durationSeconds = 3.4; avatarSrc = "data:image/jpeg;base64,$avatarData" } |
  ConvertTo-Json -Compress | Set-Content -Encoding utf8 "$env:TEMP/ez-intro-props.json"
npx remotion render src/index.tsx EzIntroOverlay 'D:/media/ez-intro.webm' `
  "--props=$env:TEMP/ez-intro-props.json" --codec=vp9 --pixel-format=yuva420p `
  --image-format=png --is-production=false
```

透明层只含画面。多层合成时保留原旁白音轨，把入场放在问候开始前约 0.22 秒。范例的头像先弹出，文字在约 0.68 秒落位，退场在片段末尾约 0.38 秒内完成。样式确认后应用到具体影片。
