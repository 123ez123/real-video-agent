# Mac 部署与继续测试

更新：2026-12-03。跨设备从仓库默认分支取得已同步的制作流程。Windows 实测不能当作 Mac 已通过；本指南提供可执行的安装与验收顺序，Mac 全链路仍待实机验证。当前任务状态见 [交接记录](mac-handoff-20261115.md)，后台原理与恢复见 [部署详解](autoloop-deployment.md)。

建议先在 Mac 建独立测试环境、跑新短片；现有 Windows 任务保留。Mac 通过后再切换飞书生产接收端。整个过程保留本人听审与最终验收，不开定时生产、自动发布，也不新增付费服务。

## 1. 取代码，重建依赖

以下命令在 **macOS 终端 zsh** 中逐段执行，某一步失败就先处理，不继续启动生产。先安装 [Homebrew](https://docs.brew.sh/Installation) 与 Xcode Command Line Tools（缺失时执行 `xcode-select --install`）。Intel Mac、旧版 macOS 的 Homebrew 支持需按其当前要求检查，不能套用 Apple Silicon 的兼容结论。

```sh
brew install git python@3.14 node@24 ffmpeg
export PATH="$(brew --prefix node@24)/bin:$PATH"
node --version
python3.14 --version
ffmpeg -version
ffprobe -version

mkdir -p "$HOME/Projects"
cd "$HOME/Projects"
git clone https://github.com/123ez123/real-video-agent.git
cd real-video-agent
git rev-parse HEAD
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[downloads,minute,test,background]'
python -m pip check
npm --prefix motion ci
npm --prefix motion run check
(cd motion && npx remotion browser ensure)
```

仓库若要求登录，使用自己的 GitHub 授权；不要把 token 写进 clone URL。已经克隆的目录用 `git status` 检查本地改动，再 `git fetch origin`、切换上述分支、`git pull --ff-only`，不要覆盖本地修改。

Python 包仍包含 `espeakng-loader`；遇到系统/架构 wheel 不支持应保留完整安装错误，不能靠删除依赖后宣称安装通过。Windows 基线为 Python 3.14.5、Node 24.15.0、FFmpeg 7+、Codex CLI 0.154.0、飞书 CLI 1.0.100、Autoloop 1.8.5；Homebrew 同一大版本的小版本可能更新，记录 Mac 实际版本。FFmpeg 必须有 `libx264`、`libass` 字幕支持，并支持 `-/filter:v`，不是只要命令存在就算通过。

第一次依赖安装、Remotion 浏览器下载需要联网。不要复制 Windows `.venv`、`node_modules`、浏览器或已运行的进程。

## 2. 中文字体、浏览器与低成本渲染检查

在 Mac 安装 [Noto CJK 官方字体](https://github.com/notofonts/noto-cjk)，选择 `Sans/OTF/SimplifiedChinese` 中的 `NotoSansCJKsc-Regular.otf` 和 `NotoSansCJKsc-Bold.otf`，通过字体册安装到当前用户。保留字体许可。预期位置为 `~/Library/Fonts/`；若实际位置不同，按实际绝对路径设置：

```sh
export REAL_VIDEO_FONT_REGULAR="$HOME/Library/Fonts/NotoSansCJKsc-Regular.otf"
export REAL_VIDEO_FONT_BOLD="$HOME/Library/Fonts/NotoSansCJKsc-Bold.otf"
mkdir -p .cache/mac-smoke
python - <<'PY'
from PIL import Image, ImageDraw
from real_video_agent.minute_pipeline import font
im = Image.new('RGB', (1000, 200), '#101113')
d = ImageDraw.Draw(im)
d.text((30, 25), '你好，我是 EZ · 中文字体检查', font=font(40), fill='#d1fe17')
d.text((30, 100), '第一步：让画面自己说话', font=font(40, True), fill='#f1f2ed')
im.save('.cache/mac-smoke/chinese-fonts.png')
PY
open .cache/mac-smoke/chinese-fonts.png
python - <<'PY'
from real_video_agent.chapter_motion import render_title
render_title({'title':'让画面自己说话','number':1,'duration_seconds':2.8},
             '.cache/mac-smoke/chapter.mp4', scale=.5)
PY
ffmpeg -v error -xerror -i .cache/mac-smoke/chapter.mp4 -f null -
open .cache/mac-smoke/chapter.mp4
```

以上只生成字体图和 2.8 秒本地动画，不调用 TTS。字体路径错误会明确失败。新字体适配覆盖 Pillow 图文渲染；**ASS 字幕和浏览器 CSS 有自己的字体选择**，默认字幕仍指定 Microsoft YaHei，Mac 会使用可用字体回退。因此还要在真实短片中检查字幕缺字、断行、EZ 字重和章节标题。Remotion 缓存尚未完整绑定 Mac 的实际回退字体；换字体后在新的输出目录验证，不复用 Windows 渲染缓存，不能声称跨系统像素一致。

公共网页采集另需 Chrome/Chromium/Edge。标准 `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome` 路径已经支持；安装 Chrome 后：

```sh
python -m real_video_agent download-doctor
python -m real_video_agent.public_capture --url https://www.nasa.gov/ \
  --out .cache/mac-smoke/nasa-public
```

检查捕获报告和实际截图，页面挑战/403 不算采集成功。该浏览器是独立未登录会话，不继承桌面登录；Remotion 的浏览器下载也不等于这个公共采集浏览器已配置。非标准浏览器路径可以用 `--browser`，后台使用配置键 `public_capture_browser`。

## 3. 本机账号、声音与宿主能力

安装与 Windows 基线相同版本的 CLI（首次先固定，升级另做验证）：

```sh
npm install -g @openai/codex@0.154.0 @larksuite/cli@1.0.100
codex --version
codex login
codex login status
lark-cli --version
```

在 Mac 重新登录；不复制 Windows 登录数据库/DPAPI 凭据。桌面 Codex 的工具和模型列表不代表 `codex exec` 的能力。首轮采用下文 `--worker-mode host`，可由当前 Mac Agent 执行调研、检查、补搜与提交；要测试后台模型时，先核对 CLI 当前账号实际可用模型，再设置预算，不复制历史模型名称作为保证。

本系列本人克隆声音按 [原片剪辑指南](private-source-feature.md) 配置 ElevenLabs。以下 Fish 纯音频路径的音色配置在 `examples/voices/selected-narrator.json`，不是早期 B 克隆音色。Fish 凭据从 `FISH_API_KEY` 读取。Mac 不读取 Windows 注册表，代码也不会自动加载 `.env`。需要实际生成声音时，在启动 supervisor 的同一终端隐式输入：

```sh
read -r -s "FISH_API_KEY?Fish API Key（输入不显示）: "
printf '\n'
export FISH_API_KEY
```

终端关闭后需重新注入，或由本人管理的 Keychain/密码管理器提供。不要粘贴到仓库、命令参数、日志或聊天。生成前核对当前账户额度；不自动购买/切换付费模型。保留当前音色和 tempo=1.0，新音频仍需重新听审。

AIHOT、Notion、宿主截图/图像生成能力须在 Mac 的宿主环境另行安装或连接，不随 Git 或 Windows 会话自动迁移。AIHOT 公共 API 可单独测试：

```sh
curl --compressed --fail --show-error --max-time 30 https://aihot.news/api/v1/agent/latest \
  --output .cache/mac-smoke/aihot-latest.md
```

这只验证 HTTP 访问，不等于安装了 AIHOT Skill 或完成了原始信源核验。GPT 封面仍依赖实时宿主图像工具；未验证后台 CLI 原生 image generation，不能把普通 PNG 当成其成功回执。本轮功能短片不生成新封面，既有四平台包装模块继续保留。

如确实需要本地原片转写，再安装 `python -m pip install -e '.[transcription]'`，在私有配置 `source_transcription` 指定本机绝对 `model_cache`。默认只用缓存，缺模型明确停下；不先下载大模型、不将转写当作听感审核。

## 4. 建立独立 Mac 中台与看板

使用新目录，避免覆盖已有部署：

```sh
export REAL_VIDEO_AUTOMATION_HOME="$HOME/.real-video-agent-mac"
export AGENT_AUTOLOOP_HOME="$HOME/.real-video-autoloop-mac"
export RVA_PROJECTS="$HOME/Movies/EZ-Agent/projects"
mkdir -p "$RVA_PROJECTS" "$AGENT_AUTOLOOP_HOME"
chmod 700 "$AGENT_AUTOLOOP_HOME"
git clone --depth 1 --branch v1.8.5 \
  https://github.com/KKKKhazix/agent-autoloop.git "$AGENT_AUTOLOOP_HOME/app"
node --disable-warning=ExperimentalWarning \
  "$AGENT_AUTOLOOP_HOME/app/bin/agent-autoloop.ts" init --agent codex --no-service --port 3361
python -X utf8 -m real_video_agent.automation init \
  --hub-home "$AGENT_AUTOLOOP_HOME" --projects "$RVA_PROJECTS"
chmod 700 "$REAL_VIDEO_AUTOMATION_HOME"
chmod 600 "$REAL_VIDEO_AUTOMATION_HOME/config.json" "$AGENT_AUTOLOOP_HOME/config.json"
python -X utf8 -m real_video_agent.automation configure-hub
```

这是固定上游 v1.8.5 的手动安装，不安装开机服务。已有目录不能重新执行 clone/init 来覆盖。`configure-hub` 将 Python 解释器、仓库 cwd 和 runtime 写进规则，因此迁移后必须在 **Mac 的已激活虚拟环境**重新生成，不能沿用 Windows rules 的绝对路径。

先只检查配置键，不输出 hub 的 owner/key：`scheduled_production` 必须 false；`worker_enabled` 初始化 false；`projects_dir`、`hub_home`、`codex_program` 均应指向 Mac。通过前面的基础检查后，可在私有配置中启用：

```sh
python - <<'PY'
from real_video_agent import automation as a
r = a.home()
c = a.config(r)
c.update(recovery_enabled=True, max_recovery_attempts=2,
         public_tool_broker_enabled=True, feedback_enabled=True,
         yield_between_jobs=True)
a.write(r/'config.json', c)
print('Configured finite recovery/broker; model worker stays disabled.')
PY
```

当前默认单项目有限调用预算不是 token/费用硬上限。先不提高并发，不重置旧预算。外接 SSD 可用于 `RVA_PROJECTS`，保持稳定卷名，断盘就停止；预留至少几十 GB 是操作建议，不是空间充足的证明，渲染前以实际盘检查为准。

## 5. 飞书测试与切换

Mac 初测使用**独立测试应用**，或先不连接飞书。Windows 仍有待验收卡片，同一飞书应用不要同时运行两个 listener。

```sh
lark-cli config init --new
lark-cli auth login --scope contact:user.base:readonly
python -X utf8 -m real_video_agent.automation configure-feishu
```

按 CLI 官方页面本人完成账号授权，启用机器人和 `card.action.trigger`。`auth login` 不能省略 scope（默认会申请更多业务域）。上面只是最小身份授权，机器人发消息/卡片的应用能力还需官方配置页面启用。`configure-feishu` 返回 `callback_verified:false` 是正常的“尚未真实验证”，必须用下面的真实卡片证明回调有效。

如以后复用旧生产应用：先按 [安全停止与切换](autoloop-deployment.md#replacing-a-live-supervisor-without-interrupting-a-model-call) 排空 Windows 运行任务、保存队列与卡片绑定，再停旧 listener；Mac 用官方本机配置流程绑定该应用并重新授权，不能从 Windows 导出会话数据库冒充登录。切换前旧卡片/SQLite/密钥的恢复需专项核验，本项目没有一键跨系统恢复旧卡片功能。

飞书配置完成后在本机私有 `config.json` 设置 `feishu_media_enabled:true`；否则卡片要求查看本机看板，不代表已发送音频或视频预览。

## 6. 启动和逐层验收

首轮保留前台终端，方便看错误：

```sh
python -X utf8 scripts/start_automation.py --home "$REAL_VIDEO_AUTOMATION_HOME"
```

浏览器打开 `http://127.0.0.1:3362/`。它只读、仅本机访问；不暴露公网端口。关终端或 Mac 睡眠会影响运行；本指南不安装 launchd/开机自启，也不新增生产定时器。停止前等待 worker 到安全边界，不能直接杀正在配音/下载的任务；主进程退出不等于 detached worker 已结束。

在第二个终端进入同一仓库、激活 `.venv`，并重新设置 `REAL_VIDEO_AUTOMATION_HOME`、`AGENT_AUTOLOOP_HOME`（shell 环境不会自动共享）。按照以下顺序验收，失败只修对应层：

1. 离线模块与类型检查：

   ```sh
   python -m pytest tests/test_font_resolver.py tests/test_autopilot.py tests/test_automation.py tests/test_background_worker.py tests/test_public_capture.py -q
   npm --prefix motion run check
   ```

2. 无真实账号回调的隔离故障恢复检查（测试目录必须全新）：

   ```sh
   mkdir -p .cache/mac-validation
   python -X utf8 scripts/automation_acceptance.py \
     --app "$AGENT_AUTOLOOP_HOME/app" --out .cache/mac-validation/bridge-01
   python -X utf8 scripts/background_acceptance.py \
     --app "$AGENT_AUTOLOOP_HOME/app" --out .cache/mac-validation/recovery-01
   ```

   它们使用隔离 hub、FFmpeg 测试图；其中模拟 owner 回答不是本人听审，也不是一条真实影片。检查报告，不把测试目录重用于下一次。

3. 真实飞书技术卡片（仅完成飞书配置后）：

   ```sh
   python -m real_video_agent.automation register mac-probe-01 \
     --keywords 'Mac 飞书确认与任务看板检查' --mode probe --gate
   python -m real_video_agent.automation emit mac-probe-01
   ```

   本人在飞书确认，看板应从等待变为 `probe_complete`；重复点击不得重复生成测试文件。不能在生产 hub 用脚本代替本人回答。

4. 新的真实短片（宿主 Agent 执行，不凭旧脚本复跑）：

   ```sh
   python -m real_video_agent.automation register mac-film-01 \
     --keywords '选择一个有真实公开原片的实拍多步骤案例，解释问题和解决方法' \
     --worker-mode host --target-duration 60 --max-duration 90 --record-usage
   python -m real_video_agent.automation emit mac-film-01
   ```

   将任务交给 Mac 的 Agent，按 `AGENTS.md` 处理 `flow/` 中 pending job，并通过 `automation submit-host` 提交。单独敲命令不会自动拥有搜索、视觉审核和全部宿主工具。保留中文听审、最终视频验收；实际检查中文字幕、原声让位、章节边界、整片解码和 SHA。到 `delivered` 才算本条交付。随后才测试 `codex` 模式的有限后台任务、真实文字反馈返工及故障恢复。

完整回归可在上述短测通过后运行 `python -m pytest -q`，保存 Mac 的日志、版本、实际耗时和 skipped 原因。Windows 历史结果不可直接填进 Mac 报告。三分钟/八分钟稳定性仍需专门验证。

## 7. 旧任务与资料怎么搬

| 内容 | 迁移方式 |
|---|---|
| 源码、通用规则、测试、说明、音色选择 | 从本分支 Git clone，记录 commit |
| 下载原片、截图、WAV、成片、逐字稿、审核/usage/失败记录 | 通过移动硬盘或私有文件传输复制整期项目，逐文件 SHA-256 对比；Git 不包含这些文件 |
| Python 环境、node_modules、渲染缓存 | 在 Mac 重建；不要拿缓存命中当成 Mac 渲染通过 |
| Fish 密钥、Codex/Notion/飞书登录 | 在 Mac 本机重新提供或授权，Git 中没有 |
| runtime 的 jobs/outbox、hub SQLite/密钥/旧卡片 | 先做私有一致性备份；不是可直接粘贴启动的便携数据包 |

当前素材项目的位置和未完成事项见交接记录。已有项目包含 Windows 绝对路径。仅修改 `projects_dir` 不足以恢复：私有 `project_locations` 可以将 ID 映射到新绝对路径（末级目录名必须等于 ID），但 `acquisition`、script 资源、检查结果等仍可能引用旧位置。保留旧副本与文件清单，逐类改活动路径，不全局替换历史审计日志；变更会使某些 hash 绑定失效，需要按当前内容重新校验。不能重写听审 JSON 来伪造继续有效。

新机器首轮优先用新 ID、新任务；旧任务接管是后续单独迁移步骤。确需接管时，先锁住并排空旧写入者、核验原始文件 SHA、保留预算/失败记录/待确认状态，再重建 Mac 运行规则与渠道映射。不能在两个 hub 同时恢复同一个旧 episode，也不能用重新 register 同名项目的方式清掉状态。

## 8. 常见阻塞与交接用语

| 现象 | 优先核查 |
|---|---|
| 找不到 node / Python 指向系统版 | `source .venv/bin/activate`、Node 24 的 PATH；GUI 启动环境与终端不同 |
| 字体图成功，字幕/标题缺字 | Pillow、libass、浏览器是三条字体链；看实际渲染和字体回退日志 |
| 看板有任务但一直等 | 是否在等本人/宿主任务、是否 worker disabled、是否预算用完；不要直接重复 emit |
| 登录浏览器能播，下载/公共截图失败 | 分开记录账号、访问限制、网络、错误网页；不搬 Windows cookies，不关闭 TLS |
| 启动报 hub already running | 核对现有服务和端口，不启动第二套相同 listener |
| worker 超时/中断且有部分文件 | `background_worker inspect PROJECT`，先查副作用和回执，再决定是否允许一次审计重试 |
| 飞书卡片可见但点了不继续 | 官方 callback 订阅、本机 listener、授权 owner、当前任务及版本绑定 |
| 预算不足或素材缺口 | 保留明确失败，不放宽事实/镜头检查或循环凑时长 |

给 Mac 新会话的任务建议：

> 请接手本仓库当前分支，先读 AGENTS.md、docs/mac-deployment.md 和 docs/mac-handoff-20261115.md。先核查本机配置和依赖，从最低成本的离线/字体/2.8 秒动画验证开始，再跑隔离恢复、真实飞书卡片、一条 60–90 秒真实素材新任务。保留本人听审和最终验收，不启用定时或自动发布，不复制旧凭据，不把 Windows 结果当成 Mac 已验证。阻塞优先改通用流程并记录真实结果；不要立即重跑旧三片或八分钟长片。

上游依据：[Autoloop v1.8.5 安装说明](https://github.com/KKKKhazix/agent-autoloop/blob/v1.8.5/INSTALL.md)、[飞书官方 CLI](https://github.com/larksuite/cli)、[Homebrew Python](https://formulae.brew.sh/formula/python@3.14)、[Homebrew Node](https://formulae.brew.sh/formula/node@24)、[Remotion 浏览器准备](https://www.remotion.dev/docs/cli/browser)。上游说明用于核对安装，不替代本项目的权限和验收边界。
