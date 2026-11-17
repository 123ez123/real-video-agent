# 早晚科技 / AI 简报：独立节目模式

与单题深度解说并存，原来的写稿、配音、视频及其他功能不删除、不改成只能做简报。用户暂定早7点、晚17点的节目用途不等于现在创建定时任务。

## 内容结构
1. 短开场：本期日期、新闻窗口、必要时说明不是全在当天发布。
2. 总览：将全部入选新闻先简报一遍，通常十条以上，至少五条可靠的独立事件；不把十条设为上限。不足五条保留研究并解释缺口，不凑数。
3. 同序详解：每条讲清事件、新变化、证据和与受众的关系，保留会改变理解的限制。总览是导航，详解必须新增信息，不能换句话重念标题。条目之间可诚实并列，不强编因果；时长随材料而定。
4. 结尾：归纳真正重要的变化或观众可用的认识，不能故意漏掉答案逼关注。

优先以AIHOT latest/hot和X社区发现线索，再回官方和原始记录核实。读取状态、抓取时间、原始发布日期、事件日期与时区分别记录；无法访问不宣称没有新闻。去重同源转载，不以曝光度代替真实性。范围不限模型，也可含公司、人物、产品、开源、研究和科技事件。用户的假设例子不是新闻事实。

模型发布应尽可能回答：发布了什么、厂商声称什么、社区实际测到什么及条件/局限、适合谁。社区个案必须保留作者、版本、输入/任务、实际输出与限制；卖家推广不是独立社区复现。找不到可信实测就明说，不伪造评价，不把官方跑分当独立实测。其他新闻不机械套模型模板。

## 文字入口
```sh
python -m real_video_agent.briefing_workflow start runs/NEW --as-of-date YYYY-MM-DD --window-start YYYY-MM-DD --edition morning
# 宿主研究、撰写brief/evidence/writing-plan与自审；真实独立事实/冷读审核并返修。
python -m real_video_agent.briefing_workflow check runs/NEW
python -m real_video_agent.briefing_workflow compile runs/NEW
```
`briefing_plan`绑定总览顺序、逐条详解、日期、来源和模型新闻的实际测评可得性。`check`只做结构和审核状态检查，不自动验证新闻；`compile`要求当前稿件独立双审通过及叙事自审绑定，输出script.md与recording-script.txt，不调用TTS/渲染/调度。

事实审核逐条核事件/发布日期、源内容、事实与声明/推论；冷读检查总览是否完整且与详解同序、详解是否提供新信息、术语解释、栏目节奏、结尾兑现。不得只审第一条或用整体自评分顶替。标题或结构字段合法不代表真有十个独立事件；相同公告拆条、假设充新闻仍由人/独立Agent判断。

若用户另外要求配音，使用 `briefing_workflow prepare-audio SOURCE DESTINATION` 将本轮通过审核的原文和证据复制到正式audio_workflow，不走单期临时合成脚本。该步骤不会合成；之后显式调用 `audio_workflow generate DESTINATION --free-online` 才会请求配音。音频编译仍验证多条总览/详解合同，不能在移交时退回单题结构。保留原音色，凭据授权范围单独核查；新文字/音频不继承旧听审结论。制作视频需另有相应请求；不自动发片或开启定时。


## New projects require the final editorial pass by default

`briefing_workflow start` now sets `require_final_edit=true`, even if the host
prepares the manuscript without `writing_assignment.prepare`. Actual fact and
cold-read passes come first; then `python -m real_video_agent.final_edit PROJECT`
creates the final-editor request. The independent final editor records an actual
review of clarity, rhythm, decision value, source fidelity and no new claims.
Any changed prose requires refreshed independent fact/cold reviews. Both text
export and audio handoff remain blocked without the current final pass.
Historical configurations and previously approved audio remain unchanged; tests
use explicitly labeled synthetic records, not real editorial approvals.
