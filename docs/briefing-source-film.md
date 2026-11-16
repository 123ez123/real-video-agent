# 多话题简报：真实资料解读版

此入口将**已经认可的原配音**与真实官网截图、官方配图、官方演示片段及短暂编辑说明混剪。它不取代单题 `editorial_workflow`，不重写稿件、不调用 TTS，也不等于只使用原创卡片的 [结构样片](briefing-storyboard-preview.md)。原正式电影工作流及其审核门禁保持不变。

## 前提与入口

先通过 `audio_workflow promote`，使用用户真实认可原话移交当前配音。保持批准包的 script、timing、WAV 不变。在目标项目中准备实际取得、检查过的本地素材和 `research/film-plan.json`：

```sh
python -m real_video_agent.briefing_film runs/VIDEO_PROJECT
```

命令不下载素材、不联网、不公开发布、不创建定时，也不是无人值守新闻服务。宿主仍负责新闻事实、素材语义、证据匹配和独立视觉审核。

## Plan 最小形状

以下数字、来源和哈希仅示例。实际 shots 必须覆盖整段原配音和全部 beats，不可直接拿示例当完成输入。

```json
{
  "scope": "private-source-news-film",
  "edition": "2026-11-16",
  "sources": {
    "story-id": {
      "url": "https://example.org/original-release",
      "author": "原作者或机构",
      "title": "原资料标题",
      "published_at": "2026-11-15",
      "rights_note": "实际许可信息、拟用范围和仍待确认的权利问题"
    }
  },
  "shots": [{
    "beat_index": 0,
    "start": 0,
    "end": 7,
    "kind": "screenshot",
    "source_id": "story-id",
    "path": "assets/original.png",
    "sha256": "填写实际素材SHA256",
    "source_url": "https://example.org/actual-captured-page",
    "label": "原文截图",
    "headline": "简短新闻标题",
    "crop": [0, 0, 1000, 700],
    "summary": ["与原页面分区显示的中文摘要"]
  }]
}
```

- `source_id` 必须属于对应 `brief.beats[beat_index].source_ids`。来源必须填写 HTTPS URL、作者、标题、发布日期及权利说明。`source_url` 可记录不同于主新闻来源的实际截图页。
- `start/end` 是**裸 WAV 时间轴**，不加生产画面的 0.35 秒偏移。25 fps 四舍五入对齐；每段边界取下一 clause 的 `raw_start`，最后一个 end 为裸 WAV 实测时长。必须顺序覆盖全部 beats，无间隙或重叠，单 shot 不跨 beat。
- `screenshot`：标签为 `原文截图` 或 `官网机器译文`；`image`：标签为 `官方配图（非实测）`。原文件保持不变，`crop` 为原图像素 `[x,y,width,height]`，只作明确裁切、等比缩放和留边，不重绘页面文字。
- `video`：标签为 `官方演示`，必须给 `source_start` 秒数及本地 path/hash。只能取真实存在的源片段；不得越界或重复利用同一素材的重叠区间来循环填时。保留批准旁白，不混入素材音轨。
- `editorial`：标签为 `中文摘要`，需要简短字符串 `summary`，无需 path。它是编辑说明，不是假产品界面或模型实测。
- 截图、配图、编辑说明每 shot 不超过 8 秒；连续真实视频可以更长。其他类型的 `summary` 可为字符串或最多两行短字符串列表，在独立区域显示，不覆盖原文。过长标题、来源或摘要会报错，不自动缩成不可读小字。

## 证据、权利与审核

真实来源不代表已获得公开再传播许可。`rights_note` 记录现有依据与缺口，不自动授予版权许可；输出明确 `rights_clearance_verified: false`。公开使用前仍须完成适用权利核查。机器译文必须明确标示，并对照原文确认关键含义。

官方宣传、官方演示、社区独立实测、编辑解释应分开。没有真实产品截图或实测结果时必须如实说明，不能用原创示意或其他模型的画面冒充。资料不足应补充查证或调整可诚实交付的范围，不能靠循环、同图机械换裁切或假审核凑成片。

## 输出和状态

每次在 `source-film/run-UUID/` 新建目录，生成 `briefing-source-film.mp4` 与 `film-qa.json`，旧产物不被覆盖。校验绑定当前批准音频、plan、素材哈希、项目内路径及渲染前后输入一致性；执行完整解码和时长检查。

成功状态仅为 `awaiting_independent_visual_review`。`formal_film_complete`、`actual_listening_verified`、`published`、`scheduled` 均为 false。独立审核者须实际查看当前 MP4，结论绑定当前输出哈希，检查字幕、素材对应、标注、可读性、覆盖完整性及填充问题。原旁白获用户认可不代表最终视频或最终混音已听审。渲染或机器检查不能替代这些结论。

### 跨新闻编辑归纳的署名

开场或结尾综合多条消息时，可为 `editorial` shot 添加 `source_ids: ["story-a", "story-b"]`，至少两个不重复来源 ID 和两个不同原始 URL，必须包含该 shot 的 `source_id`，全部存在于 `plan.sources` 且绑定当前 beat。其他画面类型禁止此字段。每个来源仍须具有完整 metadata；ID/URL 不同并不能自动证明新闻事实具有独立佐证，语义审核仍由宿主负责。

此时画面署名改为“中文摘要 · EZ编辑归纳 · 多来源”，底部为“多来源 / 各条来源见对应画面 · 期次”，不将整期编辑结论错误署给第一家机构。单一来源 shot 保留该原作者署名。
