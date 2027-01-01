# PDF to Anki Cards

[English](README.en.md) | [简体中文](README.zh-CN.md)

将 PDF、词汇表、课堂讲义、教材页面、公式资料和图文学习材料转换成经过校验的 Anki `.apkg` 牌组包。

## 演示视频

- **中文版（产品介绍版，22s）：** [assets/demo-zh.mp4](assets/demo-zh.mp4)
- **English (`yc-parody` Demo Day cut, 21s):** [assets/demo-en.mp4](assets/demo-en.mp4)

| 中文演示 (`demo-zh.mp4`) | English Demo (`demo-en.mp4`) |
| :---: | :---: |
| [![中文演示](assets/demo-zh-poster.jpg)](assets/demo-zh.mp4) | [![English Demo](assets/demo-en-poster.jpg)](assets/demo-en.mp4) |

本仓库包含一个可复用的 AI Agent Skill 和一组确定性脚本，将 Agent 辅助制卡与可靠的 `.apkg` 构建、检查和校验流程结合在一起。

## 功能特性

- 从 PDF 提取文本、目录（TOC）、标题、表格、内嵌图片、扫描页 PNG/OCR 和词表（支持 `--pages` 选页、Markdown 输出与大文件分块）。
- 从结构化卡片 JSON 构建 `.apkg`，使用稳定的模型 ID、基于内容的 GUID、一致的 HTML 转义（默认转义，显式 `html: true` 保留 HTML），以及按内容哈希去重的媒体管理。
- 同一牌组内同时支持 Basic 和原生 Cloze 填空卡（`{{c1::...}}`、`{{c2::...}}`）。
- 复用已有 `.apkg` 的笔记类型、多模板条件卡、CSS、`_` 前缀及 CSS/模板引用的媒体和 `meta` 字节（遇到 Anki 2.1.50+ `collection.anki21b` 会给出明确提示）。
- 跨平台音频支持：`none`、`reuse`、`anki-tts`（注入模板而非字段）、`macos-say`、`windows-sapi`、`linux-tts`（检测到 `ffmpeg` 时自动转为 MP3）。
- 导入前全面校验 zip CRC、`meta`、媒体映射/引用、字段数、牌组引用和卡片模板序号。
- 兼容 Claude Code、Codex、`~/.agents/skills` 和 Cursor，并提供 `doctor` 环境检查命令。

## 仓库结构

```text
.
├── SKILL.md                         # Agent skill 指令与卡片 schema
├── package.json                     # npm/npx 安装元数据
├── bin/
│   └── pdf-to-anki-cards.js         # 安装 CLI 与 `doctor` 命令
├── scripts/
│   ├── _common.py                   # 共享标准库工具函数
│   ├── inspect_apkg.py              # 检查参考 Anki 包
│   ├── extract_pdf_content.py       # 提取文本、结构、表格、图片、OCR 与词表
│   ├── build_apkg.py                # 构建 .apkg（Basic + 原生 Cloze + 参考包复用）
│   ├── generate_audio.py            # 音频复用 / 系统 TTS / Anki 原生 TTS
│   └── validate_apkg.py             # 校验最终 .apkg 完整性
├── tests/
│   └── test_suite.py                # 标准库 unittest 测试集
├── references/
│   ├── anki-apkg-format.md          # APKG 实现说明
│   ├── card-design-rules.md         # 卡片设计规则
│   └── content-modes.md             # 支持的内容模式
├── docs/
│   ├── INSTALL.md                   # 英文安装教程
│   ├── INSTALL.zh-CN.md             # 中文安装教程
│   └── USAGE.md                     # 命令示例
├── examples/
│   └── cards.sample.json            # 最小卡片 JSON 示例
└── assets/
    ├── demo-zh.mp4                  # 中文演示视频
    ├── demo-zh-poster.jpg           # 中文视频封面
    ├── demo-en.mp4                  # 英文演示视频（yc-parody 版）
    └── demo-en-poster.jpg           # 英文视频封面
```

## 快速开始

使用 npm/npx 安装为 Agent Skill：

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude
npx github:ess434879-dotcom/pdf-to-anki-cards doctor
```

支持 `claude`、`codex`、`agents`、`cursor`、`all` 及手动安装，详见 [docs/INSTALL.zh-CN.md](docs/INSTALL.zh-CN.md)。

创建并校验示例牌组（Windows 环境如遇商店别名问题，请使用 `python` 代替 `python3`）：

```bash
python3 scripts/build_apkg.py \
  --cards examples/cards.sample.json \
  --out example.apkg \
  --deck-name "Example PDF Cards"

python3 scripts/validate_apkg.py example.apkg
```

提取 PDF（需先安装 `python3 -m pip install -r requirements.txt`）：

```bash
python3 scripts/extract_pdf_content.py source.pdf \
  --pages 1-10 --format markdown --export-images assets --out extracted.md
```

运行跨平台测试：

```bash
npm test
# 或
python3 -m unittest discover -s tests -v
```

## 卡片 JSON 格式

构建器接受卡片数组，或 `{"cards": [...], "anki_tts": {"lang": "en_US"}}`。

```json
[
  {
    "type": "qa",
    "front": "What is active recall?",
    "back": "A study method where you retrieve an answer from memory before checking it.",
    "source_page": 1,
    "tags": ["study", "memory"]
  },
  {
    "type": "cloze",
    "text": "{{c1::Mitochondria}} produce {{c2::ATP}}.",
    "source_page": 2,
    "tags": ["biology"]
  }
]
```

完整字段表、音频后端和参考牌组参数见 [docs/USAGE.md](docs/USAGE.md)。

## 许可证

MIT License。详见 [LICENSE](LICENSE)。
