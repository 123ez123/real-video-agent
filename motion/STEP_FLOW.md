# 全屏动态流程图

**后续编排规则更新**：用户认可动态样式，但指出当前演示文字过多。该样例保留不重渲；下一次使用先执行 `../docs/visual-copy.md`，仅保留短节点和当前高亮，默认删除总标题、解释卡与示例讲解层的重复信息。本组件尚未按此规则修改默认画面，调用方需在下一轮制作前调整模板，不能把规则更新说成已渲染验证。

`StepFlow` 是独立的 Remotion 合成，复用现有依赖。默认示例为实拍讲述的五步流程，21.6 秒，无音频；下方示例讲解文字与当前步骤同步切换。

整条流程保持可见，当前节点亮绿、轻微放大并上移；此前节点保留完成标记，连线逐段点亮。下方展示当前步骤的重点和补充说明，结尾显示全流程完成。

在 `motion/` 中运行：

```powershell
npm run check
npm run studio
node node_modules/@remotion/cli/remotion-cli.js render src/index.tsx StepFlow D:/output/step-flow.mp4 --scale=0.6666666666666666 --codec=h264 --crf=20 --concurrency=2 --is-production=false
```

Studio 选择 `StepFlow`。组件接收 JSON props：`title`、`subtitle`、`brand`、`steps`、`finishAt`、`durationSeconds`。每步包含 `label`、`headline`、`detail`、`narration` 和 `at`（相对于流程图片段起点的秒数）。支持 3–6 步，时间点须递增。

这是数据驱动的整组模板，步骤内容与时点通过 props / 源文件控制，不承诺每个生成节点都能在 Studio 中独立修改。按帧渲染，无实时 CSS 动画。

## 与旁白对齐

正式项目应先取得配音或实拍讲述的句子时间戳，将每一步对应句子的开始时间减去流程图片段起点，写入 `steps[].at`，再渲染。可保持一张全屏流程图连续展示，也可将同一流程图按对应区间穿插于实拍之间。

本次示例时间为人工指定，未调用 TTS、未自动解析实拍声音、未接入 Agent 的自动步骤识别与镜头匹配。不要将演示称为实际声音同步已验证。无需重跑与本次独立动画无关的 Python 全量回归。
