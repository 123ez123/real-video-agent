# 已批准配音的混合画面编排

用户听审通过后，使用 `audio_workflow.promote()` 将原稿、时间轴和 WAV 原样复制到新视频项目。`user_acceptance` 必须来自用户实际批准内容，不能由工具伪造。后续步骤补充来源与镜头，不进入写稿或 TTS。

## 逐句覆盖

`brief.beats[i].reviewed_visual_sequence` 可以混合以下两类条目：

- `video`：指定已人工或宿主看过画面的 `scene_id`、`source_start`、整数 `duration_frames`。
- `reviewed_still`：指定 `reviewed_visual` 来源记录和整数 `duration_frames`。

条目的总帧数必须等于 `editorial_timeline.section_windows()` 对应解说段的帧数。按真实台词中的对象变化安排切点，不等分旁白，也不按源文件长度自动填满。每条可以使用简短 `headline`、`phase` 和 `footage_label`。

视频区间需落在已审核镜头内，绑定当前文件哈希，且不重复使用源区间。图片需包含路径、哈希、原页、作者、证据类型、用途和绑定本句原文 UTF-8 SHA-256 的 `host_review_binding`。作者附图还需同一原页的浏览器截图作为 `capture_context`。原页必须属于本句来源；不把同作者的其他作品当成当前测试。

图片裁切使用归一化 `[x, y, width, height]`。同一图像的同一实际像素区域不能通过改名重复使用，每个视图最长 8 秒。不同裁切必须观察不同的、台词确实提到的信息，不能用微小裁切变化绕过重复检查。

## 画面与动效

原帖默认 `presentation: safe_area`，文字留在标题、字幕之外。作品原图可显式选择 `full_bleed`，但必须给出审核过的裁切；浏览器截图不能使用此模式。两种展示方式都复用子像素缓慢推近，标题和来源不随图像一起缩放。

`translation: original` 标记原文；`translation: browser auto-translation` 显示“浏览器译文”。不要把机器翻译截图称为原文。作者成品、操作录像、文字日志和本片判断分别标注。材料成品可以展示质感，不能冒充修复过程录像。

## 库存与审核

已有完整、逐句绑定的混合计划时，推广流程通过真实 `episode.match()`、连续帧覆盖、文件与审核哈希、图片重复检查后，生成 `research/visual-coverage.json`。这时使用已验证的准确覆盖，避免仅按视频时长估算而错误补搜。缺失或失效的计划仍须补素材或返工。

技术通过只证明文件、时间与引用约束成立。宿主仍须检查实际成片中的台词对应、截图可读性、语义重复和镜头运动；独立复查必须绑定当前视频哈希，旧版本审核不得继承。没有直接听审能力时，音量、转写和波形检查不能作为听感通过。
