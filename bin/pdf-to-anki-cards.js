#!/usr/bin/env node
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const packageRoot = path.resolve(__dirname, "..");
const skillName = "pdf-to-anki-cards";

function usage() {
  console.log(`PDF to Anki Cards

Usage:
  pdf-to-anki-cards install --target claude|codex|agents|cursor|all [--force]
  pdf-to-anki-cards install --dir /custom/skills/dir [--force]
  pdf-to-anki-cards doctor
  pdf-to-anki-cards path

Examples:
  npx github:ess434879-dotcom/pdf-to-anki-cards install --target claude
  npx github:ess434879-dotcom/pdf-to-anki-cards install --target agents
  npm install -g github:ess434879-dotcom/pdf-to-anki-cards
  pdf-to-anki-cards install --target codex --force
  pdf-to-anki-cards doctor
`);
}

function parseArgs(argv) {
  const opts = { target: "claude", force: false, dir: null };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--target") opts.target = argv[++i];
    else if (arg === "--dir") opts.dir = argv[++i];
    else if (arg === "--force") opts.force = true;
    else if (arg === "-h" || arg === "--help") opts.help = true;
    else throw new Error(`Unknown argument: ${arg}`);
  }
  return opts;
}

function shouldSkip(name) {
  return name === "__pycache__" || name.endsWith(".pyc") || name.endsWith(".pyo");
}

function copyRecursive(src, dest) {
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    fs.mkdirSync(dest, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      if (shouldSkip(entry)) continue;
      copyRecursive(path.join(src, entry), path.join(dest, entry));
    }
  } else {
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(src, dest);
    fs.chmodSync(dest, stat.mode);
  }
}

function installTo(skillsDir, force) {
  const dest = path.join(skillsDir, skillName);
  if (fs.existsSync(dest)) {
    if (!force) {
      throw new Error(`${dest} already exists. Re-run with --force to replace it.`);
    }
    fs.rmSync(dest, { recursive: true, force: true });
  }
  fs.mkdirSync(dest, { recursive: true });
  for (const entry of ["SKILL.md", "scripts", "references"]) {
    copyRecursive(path.join(packageRoot, entry), path.join(dest, entry));
  }
  return dest;
}

function targetDirs(target, customDir) {
  if (customDir) return [path.resolve(customDir)];
  const home = os.homedir();
  if (target === "claude") return [path.join(home, ".claude", "skills")];
  if (target === "codex") return [path.join(home, ".codex", "skills")];
  if (target === "agents") return [path.join(home, ".agents", "skills")];
  if (target === "cursor") return [path.join(home, ".cursor", "skills")];
  if (target === "all") {
    return [
      path.join(home, ".claude", "skills"),
      path.join(home, ".codex", "skills"),
      path.join(home, ".agents", "skills"),
    ];
  }
  throw new Error("--target must be claude, codex, agents, cursor, or all");
}

function checkCmdExists(cmd) {
  const checker = process.platform === "win32" ? "where" : "which";
  const res = spawnSync(checker, [cmd], { encoding: "utf8", shell: false });
  return res.status === 0;
}

function runDoctor() {
  console.log("pdf-to-anki-cards doctor");
  console.log(`platform: ${process.platform} (${os.arch()})`);

  let py = null;
  for (const candidate of ["python3", "python"]) {
    const res = spawnSync(
      candidate,
      ["-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}')"],
      { encoding: "utf8", shell: false }
    );
    if (res.status === 0 && res.stdout.trim()) {
      py = { cmd: candidate, version: res.stdout.trim() };
      break;
    }
  }

  let ok = true;
  if (!py) {
    console.log("python: MISSING (install Python 3.9+)");
    ok = false;
  } else {
    const [major, minor] = py.version.split(".").map(Number);
    const verOk = major > 3 || (major === 3 && minor >= 9);
    console.log(`python: ${py.cmd} (${py.version}) ${verOk ? "[OK]" : "[OUTDATED - need 3.9+]"}`);
    if (!verOk) ok = false;

    const fitzRes = spawnSync(
      py.cmd,
      ["-c", "import fitz; print(getattr(fitz, '__version__', 'installed'))"],
      { encoding: "utf8", shell: false }
    );
    if (fitzRes.status === 0) {
      console.log(`PyMuPDF (fitz): ${fitzRes.stdout.trim()} [OK]`);
    } else {
      console.log(`PyMuPDF (fitz): MISSING (optional for APKG build, required for PDF extraction: ${py.cmd} -m pip install -r requirements.txt)`);
    }
  }

  console.log(`ffmpeg (optional, MP3 conversion): ${checkCmdExists("ffmpeg") ? "[OK]" : "not found"}`);
  console.log(`tesseract (optional, scanned PDF OCR): ${checkCmdExists("tesseract") ? "[OK]" : "not found"}`);

  if (process.platform === "darwin") {
    console.log(`TTS (macos-say): ${checkCmdExists("say") ? "[OK]" : "not found"}`);
  } else if (process.platform === "win32") {
    const hasPs = checkCmdExists("powershell") || checkCmdExists("pwsh");
    console.log(`TTS (windows-sapi): ${hasPs ? "[OK]" : "not found"}`);
  } else {
    const tools = ["espeak-ng", "espeak", "piper"].filter(checkCmdExists);
    console.log(`TTS (linux-tts): ${tools.length ? `${tools.join(", ")} [OK]` : "not found (install espeak-ng or piper)"}`);
  }

  if (!ok) {
    process.exit(1);
  }
}

function main() {
  const [command, ...rest] = process.argv.slice(2);
  if (!command || command === "help" || command === "--help" || command === "-h") {
    usage();
    return;
  }
  if (command === "path") {
    console.log(packageRoot);
    return;
  }
  if (command === "doctor") {
    runDoctor();
    return;
  }
  if (command !== "install") {
    throw new Error(`Unknown command: ${command}`);
  }
  const opts = parseArgs(rest);
  if (opts.help) {
    usage();
    return;
  }
  const installed = targetDirs(opts.target, opts.dir).map((dir) => installTo(dir, opts.force));
  for (const dest of installed) {
    console.log(`Installed ${skillName} to ${dest}`);
  }
  console.log("Restart your AI coding client or start a new session so the skill list refreshes.");
}

try {
  main();
} catch (err) {
  console.error(`Error: ${err.message}`);
  process.exit(1);
}
