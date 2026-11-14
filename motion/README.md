# 章节动画组件

在本目录运行 `npm ci` 安装锁定依赖，`npm run check` 检查类型，`npm run studio` 启动本地预览。

生产调用入口为 `real_video_agent.chapter_motion.render_title`；它读取标题、序号、副标题、时长与品牌参数，按帧生成动画，再归一到现有 FFmpeg 中间片的编码格式与时间基。不要直接把未经归一的 Remotion 文件拼入旧时间线。

本轮为本地测试渲染，不传许可密钥，使用 `--is-production=false`。将来改变实际部署或用途时应核对当时的 Remotion 许可要求；本轮不代表任何付费服务已开通。

项目本机的官方辅助 Skills 来自 `https://github.com/remotion-dev/skills`，固定提交 `7e541aa4d7361dfaca0780a565a47307eb7bdfbb` 的 `skills/remotion-best-practices` 和 `skills/remotion-render`，安装到 `.agents/skills/`。第三方指南没有复制进源码仓库，动画运行不依赖该目录，也未声称 Codex 桌面插件已连接。

组件是 React/Remotion 分层动画，序号平移、大标题遮罩入场、强调线展开、副标题渐入、退场擦拭由帧号驱动，不使用实时 CSS 动画时钟。

完整编排和最小验证方法见 `../docs/chapter-motion.md`。
