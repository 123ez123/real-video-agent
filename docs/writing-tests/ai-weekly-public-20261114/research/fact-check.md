# 事实自审

核验日期：2026-11-14；审核者与撰稿者均为当前宿主 /root，非独立审核。读取原文后对照最终稿；没有复现实验、观看演示视频或听音频。当前稿件哈希见 delivery.json。

## 原始证据

- S1：Simon Willison，2026-11-09，https://simonwillison.net/2026/Nov/9/mysterious-beeps/ 。定位：开头问题、How I built it，以及最终找到报警器段。作者亲述，不是本 Agent 亲测。读取正文，包括手工 Rough mode、拍手验证、人工确认蜂鸣。使用 Opus 5.5 启动、Fable 5.2 后续迭代；正文概称 AI，未把整个项目归给新模型。
- S2：Adobe Research，2026-11-10，https://research.adobe.com/news/decades-in-the-making-how-adobe-research-brought-relight-to-photoshop/ 。定位：功能段、Kalyan Sunkavalli 引述、发布结尾。官方资料；未独立检验成图。用户反馈属于预发布时期，正文没有写成目前确定缺陷。
- S3：Google，发布 2026-11-12，更新 11-13，https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/ 。只用于模型身份和本周发布日期。
- S4：icanwrite，更新 2026-11-13，https://icanwrite.app/ai-editing-benchmark 和 https://icanwrite.app/ai-editing-benchmark/gemini-4-hydrogen 。后者直接 open 一度不可访问，随后通过总表链接读取成功；非把访问失败当成已读。读取四项检查结果与六项漏错明细。
- S5：u/maxthescribbler，https://www.reddit.com/r/WritingWithAI/comments/1xveh4m/google_dropped_gemini_4_hydrogen_and_carbon/ 。原帖核对 84/90、合并指令 68/90 与作者自身的选择；本轮不引用精确发帖日（界面仅相对时间），本周依据 S4 更新日。S4/S5 同一作者，不算独立交叉验证。没有可靠热度对照，不称全网热门排名。

## 断言核对

|最终稿断言|出处与范围|结论/允许强度|
|---|---|---|
|本周分享找异响案例|S1 标注 11 月 9 日，故障起于文章之前|可写“本周分享”，不写项目全部本周完成|
|多个手机/平板/电脑监听|S1 说明使用两台 iPad、一台手机、两台电脑及 AI 编写工具|可概括多设备；不暗示 Claude 原生直接听音频|
|约四十厘米，随后人工找到旧报警器|S1 作者自报约 40cm，翻箱找到需要换电池的一氧化碳报警器|保留“按他的记录”；单一案例的位置估计，不是普遍精度或安全检测结论|
|手动调位置、拍手测试|S1 位置估计不佳、Rough mode、clapping mode|事实；缩小的是这个案例的一键使用承诺，不断言所有聊天产品无法找物|
|AI 帮人做专用工具|S1 个案支持的编辑判断|不外推任何人都能轻松完成或已经省时省钱|
|旅游照脸暗想改光|写作者解释用途的假设|以“比如”标记，不冒充客户或本人成功案例|
|本周 Photoshop 推出 Relight，虚拟光源可移动调整|S2 日期和功能段|官方说明；未保证任何账户免费可用，也未声称实际修复用户照片|
|人眼对人的样子敏感，小错误易显露|S2 团队负责人 Kalyan Sunkavalli（Principal Scientist）观点|转述不直译引号，不称独立专家；初稿“首席科学家”改为“科学家”，避免 Chief Scientist 头衔混淆|
|光好看也要看脸是否自然|作者针对上述观点的审美检查建议|不是本轮测得 Relight 改坏人脸的事实|
|谷歌本周新模型|S3 Gemini 4 Hydrogen，11 月 12 日|正文简称，脚注给精确版本；不转述地区/免费可用承诺|
|九十处植入错误，分四项找到八十四处|S4/S5：单篇约 6000 英文词故事；45 语法/拼写、15 重复、15 冗余、15 一致性；分别检查合计 84/90|自报测评，非抽样行业准确率；重复试验次数/置信区间未披露；未用 68/90 合并版本替代或混淆|
|相伴二十年变三十年漏查|S4 四项检查页 Missed 的 Consistency：Tomas beside him: two decades, then thirty years|准确对应 84/90 版本的漏错；没有借用合并版本独有失败|
|中文需另验，最后人核对|数据来自英文单篇；人工复核建议为编辑判断|不承诺中文效果，也不把纠错测评当事实查证或文采测评|

结果：本稿事实表述与本轮读取的来源相符，允许交用户审稿。作者自报和厂商说明的真实性没有被独立复现；不称“事实已由实验验证”。需要进入视频时另做素材、账号条件、图像/音频审核。
