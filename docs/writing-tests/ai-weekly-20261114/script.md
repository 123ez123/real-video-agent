# 本周AI：模型升级了，怎么用才划算？

时间范围：北京时间2026-11-09至2026-11-14，未包含周日。目标约3分钟，尚未配音计时。章标题与链接不读。

## 口播正文

这周AI有个挺有意思的变化：新模型刚发布，厂商自己就提醒你，日常干活，先别急着用这一款。

那它到底给谁准备的？我挑了三条消息，再看看社区实际用下来怎么样。

**强模型，挑活用**

11月9日，Anthropic发布Claude Fable 5.2，API输入和输出单价，都比上一版降了两成。但官方仍建议，大多数日常编程和知识工作先用Opus，把Fable留给更复杂的技术任务。[官方发布](https://www.anthropic.com/claude-fable-and-mythos-5-2)、[前后价格](https://www.anthropic.com/claude/fable)

这就有点像请来了大厨，也得看今天是办宴席，还是热个剩饭。

我觉得这个提醒挺实在：升级有价值，值不值得每次都用，要看你手里的活。

**社区实测，有个意外**

11月12日，Google发布Gemini 4 Hydrogen，主打更快地执行编程和智能体任务。[Google发布](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/)

写作社区里，icanwrite的开发者拿了一篇英文故事，事先放进90处错误，让模型来找。

Hydrogen分四项检查，找出了84处；把要求全塞进一次提问，只找出68处。[社区原帖](https://www.reddit.com/r/WritingWithAI/comments/1xveh4m/google_dropped_gemini_4_hydrogen_and_carbon/)、[测试方法与结果](https://icanwrite.app/ai-editing-benchmark)

咱们给AI派活，不也经常这样吗：查错字、改逻辑、润色，最好顺便写个爆款标题。一句话下去，恨不得把整个编辑部都叫来。

但这只是开发者自己公布的单篇测试，四次调用和一次调用，投入也不同，不能说拆任务一定更好。它至少让我想试试：下次审稿，把查事实和改语气分开，再看有没有漏项。

**真正使用时，已经在分工**

除了怎么提问，还有一个选择：哪一步交给谁。

本周Vercel发布的报告里，有个数字值得留意。

在它的AI网关十月份数据中，专门做分类、评分、选择的决策模型，占全部请求的26%；按公开标价估算，只占总费用的0.53%。这是这家平台的数据，不能当成整个行业。[Vercel原始报告](https://vercel.com/blog/ai-gateway-production-index-november-2026)

它们不用每次写一大段答案，做完判断就收工。看到这里，我会考虑把自动流程里的简单判断单独拿出来测试，复杂分析再交给更强的模型。

不过，怎么判断真省钱？

开源开发者Simon Willison本周提醒，光比每个token的价格，已经很难说明问题。同一份任务，不同模型可能消耗完全不同的token数量；把完成任务的成本和能力放一起看，更有意义。[Simon的分析](https://simonwillison.net/2026/Nov/10/muse-ember/)

这也是我看完这周消息，最想留下的一点。

挑一份你熟悉的工作，让新旧模型都做一遍。花了多少、漏了什么、最后你又改了多久，都记下来。

毕竟，模型宣布下班的时候，你最好也能下班。
