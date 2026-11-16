# 动态新闻样式评估（opt-in，尚未确认）

本轮有两个独立 opt-in 入口，状态不同；均不调用TTS、不改变默认风格、不自动重制整期、不发布、不设置定时。新样式须经用户确认后才可用于新的正式制作计划。

- **实际完成的16秒样片：** `briefing_style_fallback`，经明确批准采用Pillow/FFmpeg逐帧渲染。真实官方源30–41秒完整播放，末尾1秒结果停留/淡出；已完整解码，运动报警和独立视觉复核分别记录。它不是Remotion渲染结果。
- **尚未运行验证的13秒方案：**现有Remotion 4.0.543新增独立 `NewsMotionStylePreview` composition，不修改旧ChapterTitle/EzIntro/StepFlow。TypeScript检查通过，但真实渲染被环境网络接口错误阻碍，权限升级重试也未成功；没有该组件成片，不得宣称渲染通过或默认启用。

```sh
# 本次获准的实际样片入口
python -m real_video_agent.briefing_style_fallback LOCAL_WALLET_MP4 VERIFIED_SHA256 OUTPUT_PARENT
# Remotion实验入口：当前环境运行受阻，不代表已验证
python -m real_video_agent.briefing_motion_style LOCAL_WALLET_MP4 VERIFIED_SHA256 OUTPUT_PARENT
```

仅传入已核实的OpenAI Wallet官方素材。源文件保持不变，完整画面等比展示，不重绘界面、不伪造操作或独立测试。运行目录保存日志、源拷贝、视频和QA，均不入Git。更换渲染方案必须明确报告真实阻碍并得到授权，不能静默换引擎。

Remotion不是无条件MIT软件。本方案用途是私人非商业风格评估；商业/公司等其他用途须核查适用许可。`--is-production=false`仅运行配置，**不是许可豁免**。当前实际fallback依赖Pillow/NumPy/FFmpeg，不冒充Remotion验证或许可证豁免，亦不改变原始素材的使用权边界。

## 制作规则

- 全时运动必须服务内容推进。标题到证据、信息请求到行动、观察到结果，均应有可解释的运动作用。
- 背景、前后景和相机可有克制的连续运动；主标题入场后必须有稳定阅读时段。源视频内部不得为制造动感而扭曲、重绘、循环或冒充实测。
- 粒子、背景流光、字幕动画不等于叙事镜头运动。不能给静态PPT加粒子后声称完成动态节目。
- 不将所有文字持续乱动；动态背景与可读性同时满足。不要强光闪烁、无信息机械循环或遮挡原始证据。
- 未确认的新样式只制作短样片。不得擅自替换已确认的旧样式或大规模重制节目。

## 新建多话题视频的持久门禁

`promote` / `prepare-video-draft` 对今后新建 `multi_item_briefing` 的授权记录写入 `requires_continuous_motion_policy=true`。旧项目无标记保持兼容，不追溯改写。

新计划必须有 `dynamic_policy` 及：

```json
{"continuous_motion_policy":{
  "scope":"continuous-narrative-motion",
  "independent_visual_review":"required",
  "style_status":"user_confirmed",
  "style_confirmation_note":"实际确认的风格与来源说明"
}}
```

`existing_confirmed` 可用于仍有效的既有风格。`pending` 不允许进入整片制作，须先走短样片确认。此时每shot需为真实video或原创机制motion_graphic，并填写具体非字幕叙事运动观察。禁止将静态卡片、截图或‘有video标签’当作实际运动。输入声明只是可检查记录，不能自动证明审美或事实质量。

## 输出指标与独立审查

渲染后对真实输出采样，排除底部字幕区域，统计每约0.5秒非字幕图像变化、连续冻结、近乎完全相同的短循环、高对比亮度跳变。检测到异常，新的连续运动成片状态为 `blocked_motion_quality_review`；无异常仍须独立视觉审核。

这些是保守报警器：只检测明显短循环而非所有重复；采样不能完整认证光敏安全；背景粒子单独移动也可能通过像素变化检查。因此任何指标均不得把 `aesthetic_review_passed` 或 `semantic_motion_verified` 写为true。独立审阅者须实际查看当前输出，核对节奏、连贯性、可读性、真实片段完整性和动效叙事价值，结论绑定实际视频哈希。

## 本次环境实测与获准替代

2026-11-16，Remotion组件TypeScript检查通过，但实际渲染在bundle完成后被 `uv_interface_addresses` 错误阻断；经正常执行权限升级重试仍失败。没有Remotion成片，不能说该组件已渲染或视觉验证。

协调者在明确报告阻碍后批准独立的 `briefing_style_fallback` 逐帧Pillow/FFmpeg样片。它只用于本次短风格评估，保留源视频不改写、无声、不调用TTS、默认风格不变。该替代输出明确写 `remotion_verified=false` 和真实renderer，不能冒充Remotion结果。逐帧CPU处理的性能不等同GPU/Remotion，最终替代样片为16秒：原素材30–41秒完整播放，最后1秒为明确的结果停留/淡出；不承诺整期性能。

```sh
python -m real_video_agent.briefing_style_fallback LOCAL_WALLET_MP4 VERIFIED_SHA256 OUTPUT_PARENT
```

这不是Remotion许可证豁免，亦不改变来源素材的权利边界。样片出现低运动窗口仍应记录给独立审阅者，不能调低阈值隐藏。未获用户样式确认前，不推为正式默认或重制完整节目。

亮度报警解释：当前阈值统计全片累计至少3次相邻采样平均亮度变化超过35/255，不测交替频率。历史错误码 `repeated_high_contrast_flashes` 只是保守亮度变换报警，不能据此断言频闪或光敏风险已证实；大白画面的入场/收尾淡出也可能触发。保留计数和报警，不调阈值以制造通过，交独立审阅者区分自然转场与反复闪烁。
