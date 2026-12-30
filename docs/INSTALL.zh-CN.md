# 安装教程

本仓库既可以作为普通脚本工具使用，也可以安装为 AI Agent Skill。

## 使用 npm / npx 从 GitHub 安装

支持直接从 GitHub 仓库安装，无需先发布到 npm registry。

支持的目标目录：

- `claude` -> `~/.claude/skills/pdf-to-anki-cards`
- `codex` -> `~/.codex/skills/pdf-to-anki-cards`
- `agents` -> `~/.agents/skills/pdf-to-anki-cards`
- `cursor` -> `~/.cursor/skills/pdf-to-anki-cards`
- `all` -> 同时安装到 `claude`、`codex` 和 `agents`

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude
npx github:ess434879-dotcom/pdf-to-anki-cards install --target codex
npx github:ess434879-dotcom/pdf-to-anki-cards install --target agents
npx github:ess434879-dotcom/pdf-to-anki-cards install --target cursor
npx github:ess434879-dotcom/pdf-to-anki-cards install --target all
```

覆盖已有版本请加 `--force`：

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude --force
```

也可以全局安装 CLI：

```bash
npm install -g github:ess434879-dotcom/pdf-to-anki-cards
pdf-to-anki-cards install --target claude
pdf-to-anki-cards doctor
```

安装到自定义 skills 目录：

```bash
pdf-to-anki-cards install --dir /path/to/skills --force
```

## 环境检查（`doctor`）

检查 Python（>= 3.9）、PyMuPDF、`ffmpeg`、`tesseract` 和系统 TTS 工具是否就绪：

```bash
npx github:ess434879-dotcom/pdf-to-anki-cards doctor
```

## Python 依赖

APKG 构建、检查和校验仅依赖 Python 标准库。PDF 提取需要 PyMuPDF：

```bash
python3 -m pip install -r requirements.txt
# Windows 环境请将 python3 替换为 python：
python -m pip install -r requirements.txt
```

## 可选音频后端

- `none`：不生成音频。
- `reuse`：复用参考 `.apkg` 中匹配的 `[sound:...]` 音频。
- `anki-tts`：在内置卡片模板中注入 Anki 原生 `{{tts <lang>:...}}`。
- `macos-say`：macOS `say`（检测到 `ffmpeg` 时自动转为 `.mp3`）。
- `windows-sapi`：Windows PowerShell `System.Speech`（检测到 `ffmpeg` 时自动转为 `.mp3`）。
- `linux-tts`：`espeak-ng`、`espeak` 或搭配 `.onnx` `--voice` 模型的 `piper`（检测到 `ffmpeg` 时自动转为 `.mp3`）。
