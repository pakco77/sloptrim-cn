# sloptrim-cn · Editor-CN

> **中文 AI 文风 Linter：本地扫描中文 AI 腔，只修命中的句子，保留事实与立场，不把文章洗成白开水。**

它回答的不是「这段文字是不是 AI 写的」，而是：

> 这段文字是不是带着明显、重复、可识别的中文 AI 写作习惯。

架构移植自 [sloptrim](https://github.com/seyedehsanhadi/sloptrim)（Apache-2.0），模式库面向中文互联网写作（公众号 / 小红书 / 知乎 / 即刻 / AI 自媒体 / 汇报材料）全部重写。**纯本地、纯 Python 标准库、无网络、无模型——你写的东西不出这台机器。**

---

## 30 秒开始

**作为一个 Agent Skill 启用（推荐）**——它已经被验证可以装进任何读取 `SKILL.md` 的 Agent：

```bash
# Kimi Work
cp -R dist/editor-cn "$HOME/Library/Application Support/kimi-desktop/daimon-share/daimon/skills/editor-cn"

# Codex（OpenAI）
cp -R dist/editor-cn ~/.codex/skills/editor-cn

# WorkBuddy
cp -R dist/editor-cn ~/.workbuddy/skills/editor-cn

# Claude Code
cp -R dist/editor-cn ~/.claude/skills/editor-cn
```

重启 Agent，然后说：**「用 editor-cn 检查这篇文章」**。

**Claude Code 全自动模式（存盘即查）**——把本仓库作为 plugin 安装，PostToolUse 守卫会在每次保存 `.md/.txt` 后自动打分：

```
/plugin marketplace add pakco77/sloptrim-cn
/plugin install sloptrim-cn@sloptrim-cn
```

**纯命令行，零安装**：

```bash
python scripts/detect.py --pretty article.md   # 中文报告
python scripts/detect.py article.md            # JSON，给 Agent 读
python scripts/detect.py --clean article.md    # 字符层清洗（零宽字符、非标准空格）
```

依赖：Python 3.9+。钩子需要 Node。没了。

输出长这样：

```text
Score: 58 / 100（mixed · 混合）

命中：
- 「不是 X，而是 Y」对立金句 × 4 —— 第 3、5、7 段
- 假洞察 / 强行拔高 × 3 —— 第 2、9 段
- AI 时代套话 × 3

建议：
- 优先修改第 3、7、11 段；只改命中句，保留数字、事实与立场。
```

## 核心场景

- **公众号 / 小红书 / 知乎发文前**：最后一道检查，把「AI 自媒体腔」拦在发布前。
- **Agent 写完中文稿之后**：Skill 自动分级——干净就不动，轻微就点修，通篇 AI 腔才整体改写，最多两轮。
- **商业报告 / 汇报材料**：抓出「赋能、抓手、闭环、颗粒度」式黑话密度。
- **跨模型复制粘贴的稿子**：`--clean` 清掉肉眼不可见的零宽字符残留。
- **团队风格基线**：`.sloptrim-cn-allow.txt` 白名单记录作者自己的固定表达，不计分——人味不是标准化出来的。

## 核心能力

| 能力 | 说明 |
| --- | --- |
| 24 个机器可检模式 | 对立金句、假洞察、AI 时代套话、互联网黑话、三段式、金句强迫症、空泛过渡、机械节奏、机器人腔、字符层残留……全目录见 [references/patterns.md](references/patterns.md) |
| 4 个通读判断模式 | 过度完整、开头复述题目、模板化个人经历、和稀泥结尾——检测器不假装能判的，留给改写流程 |
| 0–100 分 + 五档 | 干净 / 轻微腔调 / 混合 / 明显 AI 腔 / 通篇 AI 腔；守卫阈值 40（strict 模式 20） |
| 命中即定位 | 每个命中给出**原句 + 段落号 + 改法**，不是一句「有 AI 味」就完事 |
| 密度宽容 | 「不是 X 而是 Y」一篇留一处不算病；免费额度 + 千字密度归一化，短文本不误伤 |
| 白名单 | 作者的固定表达习惯豁免计分 |
| 事实保留契约 | 数字、单位、日期、人名、引用、术语一字不动；不编造；不超过原文 1.25 倍 |
| 防洗平自检 | 修过头（句长均匀、段段闭环、没有犹豫）和 AI 腔一样会被拦下 |
| Agent 钩子 | SessionStart 注入中文写作契约；PostToolUse 存盘即查、超阈值提示只修命中段 |

## 工作方式

```text
Agent 写完中文内容 → 保存 .md/.txt → 本地扫描 → 命中模式
→ score + 原句 + 段落 → 超阈值 → 只修命中句（最多两轮）→ 再次扫描
```

## 它做不到什么

**它不能证明一段文字是谁写的。** 分数描述的是文字，不是人。它不是作者鉴定器，
也绝不能当作者鉴定器用——不要拿分数去指控、处分任何人。
如果机构或平台要求披露 AI 辅助，本工具不免除这项义务。见 [ETHICS.md](ETHICS.md)。

## 目录结构

```
sloptrim-cn/
├── SKILL.md                  # Agent 改写契约（沉默原则 / 保留清单 / 防洗平）
├── scripts/detect.py         # 检测器：纯标准库，JSON / --pretty / --clean
├── references/patterns.md    # 模式目录：每个模式的命中例句与改法
├── hooks/                    # Node 钩子：activate / guard / lib
├── install/                  # Claude Code 斜杠命令
├── .claude-plugin/           # plugin 装配
├── .cursor/rules/            # Cursor 规则
├── dist/editor-cn/           # 跨平台 Skill 安装包（Kimi / Codex / WorkBuddy / Claude）
├── tests/test_detect.py      # 28 个测试，纯标准库 unittest
└── ETHICS.md                 # 伦理边界
```

## 致谢与许可

架构（检测器 JSON 契约、五档评分、钩子三件套、沉默原则、防洗平自检）移植自
[sloptrim](https://github.com/seyedehsanhadi/sloptrim)，作者 Seyed Ehsan Hadi，Apache-2.0。
模式库与全部中文规则为面向中文互联网写作的原创内容。本项目以 Apache-2.0 发布，
见 [LICENSE.txt](LICENSE.txt) 与 [NOTICE](NOTICE)。
