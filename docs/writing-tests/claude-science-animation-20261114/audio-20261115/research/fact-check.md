# 事实核查

|口播要点|核验与表达界限|
|---|---|
|帖子五百多分，有人肯定、有人希望慢一些|[原帖](https://www.reddit.com/r/Anthropic/comments/1woy8ya/from_everything_we_can_ever_see_to_planck_length/)检索快照显示 +552，日期 2026-09-24。分数是抓取值。开头以转述表明评论者想放慢银河系及周边尺度段。|
|跨尺度缩放、代码绘制、预览和交互|均按原帖作者自述。网页外壳能获取，未运行其中的作品或读到完整的项目代码。不采用作者自报制作耗时、代码行数和科学比例准确性。2026-09-24 为历史贴，不使用“这两天爆火”。作者明确说借鉴《十的次方》，参照 [Eames Office](https://www.eamesoffice.com/the-work/powers-of-ten/)。|
|改变镜头时间、根据时间绘制画面|用手机地图讲明位置、缩放和时序。这是机制类比，放慢银河系是可提出的修改，未声称作者已经修改。动画可先算镜头再渲染，网页也可按输入实时刷新。参考 [Manim 官方示例](https://docs.manim.community/en/stable/tutorials/quickstart.html) 和 [Remotion 时间设置](https://www.remotion.dev/docs/timing)。这两个框架不是《时间之箭》的实现。|
|《时间之箭》撞击场景|原始 [v1.1 发布](https://github.com/abhishekpradhan/the-arrow-of-time/releases/tag/v1.1) 720p 下载成功。26,844,467 字节，372 秒，1280×720，含视频和音频流。SHA-256 `258100206bac58f02f0739ba97135ce082d5b2790374a1d78c7f6fcc20d36fd9` 与作者校验表匹配，两路全解码通过。检查约 1:39–1:54 的抽帧，画面可见熔融地球、撞击、橙色碎屑与之后出现的月亮。未做实际听感审核。|
|碎片位置和温度来自模拟|[固定版本镜头源码](https://raw.githubusercontent.com/abhishekpradhan/the-arrow-of-time/v1.1/film/shots/moon.ts) 读取 `impact.json` 和 `impact.bin.gz`，处理位置和温度等。 [作者模拟说明](https://github.com/abhishekpradhan/the-arrow-of-time/tree/v1.1/tools/assets/giant_impact) 记录使用 SWIFT 模拟条件。 [制作记录](https://github.com/abhishekpradhan/the-arrow-of-time/blob/v1.1/docs/making-of.md) 分开描述早期撞击和之后的月亮镜头。此处只检查来源与表现，未复跑物理模拟或考证逐粒子精度。 [NASA](https://science.nasa.gov/moon/formation/) 说明巨撞类是主要起源解释，具体历史仍通过证据与模型推断。|
|登月舱是动画，录音来自 NASA|检查 3:56 抽帧，见登月舱和月面。 [仓库](https://github.com/abhishekpradhan/the-arrow-of-time) 片尾及第三方资料清单标明阿波罗十一号通话来源。音轨解码成功，从著录确认来源，未通过实际收听识别通话。|
|代码可组织外部素材|本片仓库明确列地图、星表、模拟数据、录音。作者对 Claude 分工为自述，项目产物不能证明每行代码由谁写、多少次迭代或是否普适。保留这个区别。|
|人物改用更多剪影|[作者制作回顾](https://www.reddit.com/r/ClaudeAI/comments/1wssfic/the_arrow_of_time/)明确表示三维人物效果欠佳，因此多用剪影。对动作与纹理的取舍是主持人对讲述目的的判断。|

主案例论证只涵盖作品的代码与输入数据，月球起源给到必要的假说归属。未把视觉逼真当作科学验证，也未按一条作品估计制作成本或成功率。
