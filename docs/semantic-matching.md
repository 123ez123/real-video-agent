# 本地中文语义匹配：实测与边界

## 已交付

- `real_video_agent/semantic_matching.py`：真正运行本地中文句向量，强制先筛来源、作品、审阅候选 ID 和可选模型版本，再计算余弦相似度。没有关键词或模拟模型 fallback。
- `tests/test_semantic_matching.py`：11 项契约测试及 3 项可选择执行的真实模型 CPU 测试。本次 14 项全部通过。契约测试的 `RecordingEncoder` 只用于验证代码行为，不是模型效果证据。
- `runs/semantic-matching/benchmark.json`：完整实际分数、全部测试句、正负标签、输入 SHA256、模型版本及时间。参考片首分钟字幕只是回归语料；未扩展旧参考片剪辑功能。
- `.models/bge-small-zh-v1.5-semantic/download-manifest.json`：模型与 tokenizer 的实际下载 URL、版本和 SHA256。

这只是文本候选召回组件，不是视觉理解、事实核验、版权审核、ASR 或剪辑发布功能。已有字幕中的模型名称、发布日期、价格等都按原文作为检索语料，**本组件没有核实其真实性**。人工语言正负例也不是可用于成片的素材证据。

## 模型来源与许可

- 原模型：[BAAI/bge-small-zh-v1.5](https://huggingface.co/BAAI/bge-small-zh-v1.5)，固定版本 `7999e1d3359715c523056ef9478215996d62a620`。
- 官方模型卡声明 MIT，并明确 released models 可免费商用。保留了官方 README。发行时仍应保留上游的许可证/声明。
- ONNX 转换：[Xenova/bge-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5)，固定版本 `75c43b069aac4d136ba6bc1122f995fedcfd2781`。这是 Hugging Face Transformers.js 常用转换仓库，不是 BAAI 自己发布的 ONNX 文件。转换卡注明 base model，但没有单独声明 license 字段；不能误称已发现独立转换许可证。
- 权重 `onnx/model_quantized.onnx`：24,010,842 字节，约 22.9 MiB。固定版本的 `quantize_config.json` 声明 `QInt8`、per-channel、reduce-range。
- 使用官方 BAAI tokenizer JSON；不执行仓库 Python 代码，不加载 pickle，不用 `trust_remote_code`。组件本身不联网、不安装、不下载。
- 推理：ONNX Runtime 1.23.0，NumPy 2.2.6，tokenizers 0.22.2，CPUExecutionProvider，2 个 intra-op 线程、1 个 inter-op 线程。没有安装 GPU torch，无付费调用、无密钥。
- 按上游说明使用最后一层 CLS 向量再 L2 归一化，512 维。不是 mean pooling。

权重 SHA256：`15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc`

Tokenizer SHA256：`48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26`

组件启动时检查上述两个哈希，缺文件或不匹配直接报错。不自动下载新版本或降级。超出 512 token（含特殊 token 和可选查询前缀）也报错，调用方需要显式切分，不能静默截掉后半句。

## 安装与复跑

本次独立环境位于 `$SEMANTIC_VENV`；tokenizers 安装在其中，NumPy/ORT 通过只读 `.pth` 复用已存在的 `$FRAMEWORK_VENV/lib/python3.12/site-packages`。没有修改共享环境。

新环境可正常从 PyPI 安装三个小型 CPU 依赖，仍不需要 torch：

```bash
python3 -m venv .venv-semantic
.venv-semantic/bin/python -m pip install numpy==2.2.6 onnxruntime==1.23.0 tokenizers==0.22.2
```

只需从上述固定版本下载两个数据文件到同一目录，并核对 SHA256：

```text
https://huggingface.co/BAAI/bge-small-zh-v1.5/resolve/7999e1d3359715c523056ef9478215996d62a620/tokenizer.json
https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781/onnx/model_quantized.onnx
```

本机真实测试命令：

```bash
REAL_VIDEO_SEMANTIC_MODEL_DIR="$PWD/.models/bge-small-zh-v1.5-semantic" \
  $SEMANTIC_VENV/bin/python -m unittest discover \
  -s tests -p 'test_semantic_matching.py' -v
```

不设置环境变量时，真实模型测试会明确跳过；它们的跳过不能汇报为真实模型通过。本次真实模型测试已执行，不是跳过。本报告只声明该组件的测试，不声明整个项目通过。

## 接口与必须保留的证据门槛

```python
from real_video_agent.semantic_matching import (
    Candidate, MatchingScope, MatchPolicy, OnnxChineseEncoder, rank_candidates,
)

encoder = OnnxChineseEncoder(".models/bge-small-zh-v1.5-semantic")

# 这里的描述、source/work/model 只用于展示 schema，不能作为真实审批证据。
candidates = [Candidate(
    candidate_id="reviewed-scene-001",
    text="人工核对过的该片段画面说明",
    source_id="exact-reviewed-source",
    work_id="exact-reviewed-work",
    model="exact-model-version",
)]

# 必须来自外部真实审查。不要照抄此示例生成批准记录。
scope = MatchingScope(
    allowed_source_ids=frozenset({"exact-reviewed-source"}),
    allowed_work_ids=frozenset({"exact-reviewed-work"}),
    approved_candidate_ids=frozenset({"reviewed-scene-001"}),
    approval_record="external-evidence-record",
    required_model="exact-model-version",
)
result = rank_candidates(
    "需要匹配的旁白句子", candidates,
    scope=scope, encoder=encoder, policy=MatchPolicy(top_k=5),
)
```

- `scope` 没有宽松默认值，来源/作品/候选 ID 集合必须非空。未通过范围的候选连 embedding 都不会计算。没有可用候选则返回 `no_eligible_candidates`，不调用模型、不借无关素材补位。
- `approved_candidate_ids` 是调用方的外部审查结果，不是这个模块自己作出的审批。这个组件只能检查 ID/字段一致性，不能证明调用方的批准为真，也不能防止调用方重用批准 ID 后更换内容。
- 对“某个模型做出的真实作品”，调用方应先使用既有 `validate_model_provenance`，进一步把候选 ID 绑定到核对过的视频 SHA256、精确时间段、作品及模型版本。只拿整片标题或同主题标签不够。
- 不能把某个来源整体批准后，让未核对的其他时间段自动进入 `approved_candidate_ids`。字幕里的模型名与 `Candidate.model` 也不构成真实来源证明。
- 对参考字幕回归，scope 只能表示“这些参考字幕允许检索”，不能因此变成“原始模型输出已经验证”。
- 结果包含 `ranked`、`excluded`、`decision`、`top_margin`、`eligible_count`、`policy`、`approval_record` 和文字 `boundary`。`provenance_verified`、`score_is_probability` 恒为 False。
- 所有非空选择的 `decision` 均以 `review_required` 结尾。默认 similarity 0.65、margin 0.06 只是未校准操作规则；不是可信概率，也不是自动渲染许可。单候选不能声称领先其他候选。

## 真实小样本结果

日期：2026-11-12（UTC）。Linux x86_64，运行时有其他任务，因此时间仅代表这台机器当时的实际测量。

### 23 条首分钟已审阅字幕

输入：`runs/model-originals/reviewed-captions.json`，SHA256 `db7e50acdefe8aba5574e69e424821e95d975d96ce862e4b8de43b2efa95643a`，来源仅为用户参考文件 `/tmp/drive_video_aZ1gQJWF0cw.mp4` 的既有转录。

预先写了 10 条自然语言改写查询及对应字幕正例：机械钟、街区枪战/赛车、发布日期、接口降价、做钟实际成本、省钱原因、输出单价、主动停手、不给参考图、Token 减少。

- 默认短句对短句模式不添加查询指令：Top-1 为 **7/10**，Top-3 为 **10/10**。
- 对照使用官方查询前缀 `为这个句子生成表示以用于检索相关文章：`：Top-1 为 **7/10**，Top-3 为 **9/10**。
- 默认模式 Top-1 失败的三个查询是“任务结束后模型会自己停下来”“没有给模型任何示例图片”“工作中使用的词元数量变少了”。它们不能被包装为成功自动选镜。
- 默认无指令适用于这里的短句语义匹配；长篇文档检索可显式传 `query_prefix=QUERY_PREFIX`，需在自己的数据上重新测。这个小样本不是泛化能力证明，也没有测关键词检索基线。

### 6 组人工正例、无关负例、同主题难负例

- 正例超过无关负例：**6/6**。
- 正例超过否定/数字改动的同主题难负例：**5/6**。
- 明确失败：“机械计时装置能够准确走时”把“齿轮互相穿模，根本不能带动时针走时”排到正例前。默认分数为 0.5104 对 0.4976；这一结果不能用作画面确实能走时的证据。
- 数字风险：8 美元正例 0.7879，80 美元难负例 0.7669，差距仅 0.0210，结果标记 ambiguous。即使两者都高于 0.65，也不能相互替代。
- 词元减少/增加同样容易混淆：0.5814 对 0.5519。否定和数字必须用外部事实/画面核对，不能只依赖句向量。

### 速度

最终默认模式测量：加载与哈希检查 0.36 秒；23 句一次 embedding 的 10 次热运行中位数 0.049 秒（范围 0.044–0.112 秒）；一条查询加 23 候选、未缓存，排名中位数 0.069 秒。

先前有并发负载的对照测量约为每批 0.18 秒、每次排名 0.22 秒。不要把两次负载差异说成去掉查询前缀带来 3 倍加速。这里没有候选缓存、GPU、批处理队列或长期服务压测。

## 重做相同检索评估

完整查询、正例 ID、负例和得分都保留在 `runs/semantic-matching/benchmark.json`，可按同样候选顺序重跑；不需要下载其他视频：

```python
import json
from pathlib import Path
from real_video_agent.semantic_matching import *

report = json.loads(Path("runs/semantic-matching/benchmark.json").read_text())
captions = json.loads(Path(report["source"]["path"]).read_text())["captions"]
candidates = [Candidate(f"cap-{i:02}", row["text"], "reference", "caption-corpus")
              for i, row in enumerate(captions)]
scope = MatchingScope(frozenset({"reference"}), frozenset({"caption-corpus"}),
                      frozenset(c.candidate_id for c in candidates),
                      "caption retrieval regression, not model output verification")
encoder = OnnxChineseEncoder(".models/bge-small-zh-v1.5-semantic")
for case in report["caption_retrieval"]["results"]:
    result = rank_candidates(case["query"], candidates, scope=scope,
                             encoder=encoder, policy=MatchPolicy(top_k=3))
    print(case["query"], case["positive_ids"],
          [(r.candidate.candidate_id, r.similarity) for r in result.ranked])
```

当前建议：作为**已核对素材范围内的 Top-3 辅助召回**，保留人工/视觉/事实核验；不能用它自动证明模型作品、发布日期、成本、物理正确性或任何数字。
