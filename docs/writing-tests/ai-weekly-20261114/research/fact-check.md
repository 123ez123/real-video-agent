# 来源、日期与数字核查

日期：2026-11-14，北京时间。研究与自审：/root。未调用被报道产品，没有独立复现实验。本期是有主题的三条精选，不是全网热度排行榜，也不是完整周报。

| 稿中事实 | 原始出处/定位 | 时间与口径 | 核查边界 |
|---|---|---|---|
| Fable 5.2发布、日常先用Opus | [Anthropic公告](https://www.anthropic.com/claude-fable-and-mythos-5-2)，Introduction/When to use | 公告2026-11-09；针对多数coding和knowledge tasks，推荐先Opus5.5 | 官方产品定位，不是独立性能结论；没有把Mythos限制访问写成公众可随意用 |
| API两种单价各降两成 | [官方产品页](https://www.anthropic.com/claude/fable)，Availability and pricing；公告 | 5.1标准输入$10/百万tokens、输出$50；5.2为$8、$40；(10-8)/10=(50-40)/50=20% | 不包含fast mode、缓存、地域加价；不等于完成任务总账单下降20%，不是会员费降价 |
| Hydrogen本周发布、执行定位 | [Google公告](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/) | 公告2026-11-12；编程与agent workflows | “主打”保留官方定位，不声称本轮测得更快或全任务领先 |
| 社区作者与结果 | [r/WritingWithAI原帖](https://www.reddit.com/r/WritingWithAI/comments/1xveh4m/google_dropped_gemini_4_hydrogen_and_carbon/)，作者u/maxthescribbler；[作者结果页](https://icanwrite.app/ai-editing-benchmark) | 结果页更新11-13；Hydrogen测试日期11-13；一篇6,000词英文故事，90个人为植入问题：45语法拼写，15重复，15冗余，15一致性 | 同一作者的帖子和站点不是两份独立证据；作者有写作产品利益关系；这不是中文口播质量评估，不测感染力 |
| 84/90与68/90 | [四项分别检查](https://icanwrite.app/ai-editing-benchmark/gemini-4-hydrogen)、[合并检查](https://icanwrite.app/ai-editing-benchmark/gemini-4-hydrogen/all-in-one) | 四项各一次调用，分别读取全文；对照为一次同时查四项。命中按文本匹配计分。网页未列重复实验数和置信区间 | 比较不只改变措辞，还改变调用数与成本。不能称同预算因果试验、稳定准确率、拆任务普遍更好。口播保留单篇、自报及投入不同 |
| 决策模型请求26%、费用0.53% | [Vercel报告](https://vercel.com/blog/ai-gateway-production-index-november-2026)，Decision models account for 26% of all requests、About this data | 发布11-09；分析截止2026年10月的匿名聚合网关流量；26%分母为网关全部请求，0.53%为全部费用，按公开标价估算而非客户实际账单 | 不是全行业份额、不是同比降本幅度、不是等难度任务对照、不能说节约99.47%；请求数不是token数。绝对分类样本数在正文未披露 |
| 专家观点：每token价格不足以比较完成任务成本 | [Simon本人文章](https://simonwillison.net/2026/Nov/10/muse-ember/)，正文价格表之后 | 2026-11-10；关于推理token消耗与cost per task/能力组合 | 转述有归属，不虚构“专家一致认为”；“返工时间”是本稿作者进一步建议，不归为Simon原话 |

身份依据：[Simon个人介绍](https://simonwillison.net/about/)。本轮实际读取正文，采用开源开发者的具体判断，不凭头衔替代证据。

## 未入选材料

- 聚合周报有本周热度线索，但不直接引用里面的排行榜、成本和裁员判断。
- 关于CMU九个agent的新闻线索发现已有十月/十一月初材料，不把它当作本周新研究。
- Fable社区存在不一致的主观体验，但缺少可比条件，未概括成“社区一致好评/翻车”。
- Simon的Fable画鸟max失败是有归属的单次结果；为了三分钟信息负担，没有将其加入本期，不用一个失败概括模型能力。
- Adobe MAX亦在本周，作为候选但未入本期；三分钟限定下保留更一致的成本与任务分工主线。

## 允许的结论

本期提出“按自己的任务测试新旧模型，并把返工计入成本”的建议。三条消息支持值得尝试的方向，不足以证明所有自动流程都应多模型拆分，也不保证更省钱。
