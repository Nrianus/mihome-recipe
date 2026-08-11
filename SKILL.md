---
name: mihome-recipe
description: >
  从小红书、下厨房、抖音或本地做菜视频提取食材、用量、火候、温度和步骤，
  整理成简练中文菜谱，并用内嵌萌系手写字体自动打印到已配置的局域网 ESC/POS 小票机。
  用户发送 xhslink、xiaohongshu、xiachufang、douyin 链接，或说“读取菜谱”
  “总结做菜视频”“打印菜谱”“直接打印”时使用。
---

# MiHome Recipe

把菜谱链接或做菜视频转成可执行、可打印的中文菜谱。默认先向用户展示菜谱，
随即打印到已授权的家庭小票机；不要在展示与打印之间请求确认。

## 固定行为

- 输出语言为中文，标题在首行。
- 只保留做菜所需的食材、用量和操作步骤；删除社交媒体口播、表情和推广语。
- 保留来源中的精确克数、毫升、勺数、温度和时间，禁止补造。
- 食材或调味料未给出用量时写 `自备`，食材行不得写 `未注明`；来源明确写
  “适量”时才写 `适量`。未给出的火候、温度或时间仍可写 `未注明` 或在步骤中省略。
- 先在对话中输出规范化菜谱，再立即打印；两步之间不等待用户确认。
- 默认只打印到 `config.json` 中已授权的 `192.168.31.5:9100`。
- 登录、验证码、付费墙或反爬门禁不得绕过。安全门禁要求停止时，不打印不完整菜谱。

## 工作流

### 1. 识别来源

根据链接或文件类型选择平台流程，并读取
[`references/platform-workflows.md`](references/platform-workflows.md)：

- 小红书：使用内置 `scripts/xhs_extract.py`，并执行内置账号安全门禁。
- 下厨房及其他结构化菜谱页：按内置结构化来源策略读取和校验。
- 抖音或本地视频：使用内置 `scripts/video_analyzer.py`，结合画面、文字和音轨。
- 混合来源：以结构化页面的明确用量为准，视频只补充操作细节，并注明冲突。

### 2. 提取来源事实

至少收集：菜名、食材、调味料、用量、准备动作、步骤顺序、火候、温度、时长。
视频分析时使用平台参考中的结构化提示词，并核对字幕/口播与画面文字。缺失项保持
未知，不得以常识填充为来源事实。

### 3. 规范化

读取 [`references/recipe-format.md`](references/recipe-format.md)，按其中模板整理。
食材一行一个，步骤一行一句。重复调味料合并；“少许”“一把”等来源原词可以保留。
必要的食品安全提醒放在最后，明确标为提醒，不替换来源给出的时长。

### 4. 展示并自动打印

先将完整规范化菜谱作为对话更新展示给用户，随后立即执行打印，不提问。
把完全相同的文本保存为 UTF-8 临时文件，再运行：

```bash
SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/mihome-recipe"
"$SKILL_DIR/.venv/bin/python" "$SKILL_DIR/scripts/print_receipt.py" /path/to/recipe.txt
```

如果 `.venv` 不存在，先运行一次：

```bash
python3 "$SKILL_DIR/scripts/setup_environment.py"
```

该环境同时包含打印、小红书公开信息提取和视频分析所需的 Python 包。

打印成功后在最终答复写明目标地址和成功状态。失败时保留已展示的菜谱，检查网络、
端口和 CUPS 队列；不要改投其他打印机，也不要连续重复打印。

## 打印配置

配置在 [`config.json`](config.json)。当前默认值：

- 纸宽：576 dots（80mm）
- 字体：内嵌“平方萌萌哒”
- 字号：正文 39、标题 55
- 页眉：内嵌品牌 Logo，高 117 dots，居中置于菜名上方
- 传输：TCP raw socket
- 地址：`192.168.31.5:9100`
- CUPS 备用队列：`Dark_Scale_Receipt`

字体文件位于 [`assets/fonts/PingFangMengMengDa.ttf`](assets/fonts/PingFangMengMengDa.ttf)，
打印脚本直接读取 Skill 内的相对路径，换电脑后无需安装系统字体。字体缺少某个字符时
脚本会在出纸前停止；把该字符等义改写在对话和打印正文中，例如把 `℃` 写成 `度`，
再重新预览。禁止只修改打印文本而不修改对话正文。

Logo 文件位于 [`assets/mihome-logo-blue.png`](assets/mihome-logo-blue.png)。默认每次打印都显示；
脚本按透明度或近似背景色自动裁掉外围留白，并保持比例缩放。只有用户明确要求无 Logo 时才使用
`--no-logo`。

预览或离线验证不会出纸：

```bash
"$SKILL_DIR/.venv/bin/python" "$SKILL_DIR/scripts/print_receipt.py" \
  /path/to/recipe.txt --output /tmp/recipe.escpos --preview /tmp/recipe.png
```

只有用户明确要求更换打印机时才修改 `config.json`。

## 依赖与降级

- 本 Skill 不依赖其他已安装 Skill；相关规则与脚本已经内嵌。
- 默认字体和字号已内嵌；不要依赖用户目录或操作系统预装字体。
- 视频分析需要 `ARK_API_KEY` 或 `OPENAI_API_KEY`。可复制
  [`agent_config.example.toml`](agent_config.example.toml) 为 `agent_config.toml` 后配置模型，
  或直接使用环境变量与内置 `scripts/models.json`。
- 视频模型未配置时，可用公开页面文本、可获得的字幕、关键帧 OCR 和音频转写降级；
  仍不得推测精确用量。信息不足则说明缺失，不打印伪完整版本。
- 本地 ASR 可选依赖 `ffmpeg` 与 `faster-whisper`，缺失时跳过 ASR，不影响图文菜谱、
  结构化网页或视觉模型分析。
- 使用目标电脑可用的浏览器和网络能力；不要临时安装未经用户授权的替代抓取组件。
- 分发或修改本 Skill 时保留
  [`references/third-party-notices.md`](references/third-party-notices.md) 及其中的许可证。
