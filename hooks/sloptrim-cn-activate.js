#!/usr/bin/env node
// SessionStart 钩子：按当前模式注入中文写作契约。
'use strict';
process.on('uncaughtException', () => process.exit(0));
process.on('unhandledRejection', () => process.exit(0));
const fs = require('fs');
const { readMode, writeMode, contract, LEVELS, sweepLedgers, FLAG } = require('./sloptrim-cn-lib');

// 模式开关在本钩子第一次运行时写入，所以开关不存在是唯一可靠的“还没用过”信号。
let firstRun = false;
try {
  firstRun = !fs.existsSync(FLAG);
} catch (e) { /* 配置目录不可读：保持安静，别每个会话都重复欢迎 */ }

const WELCOME = [
  'sloptrim-cn 已安装并开启。',
  '',
  '通过文件编辑工具保存的中文散文，会按中文互联网 AI 腔模式库打分。',
  '纯文本接受至 512 KB，检测器扫描前 256 KB。命中的模式会被点名，',
  '以便在文件发出前只修问题句。代码、配置和提交信息不受影响。',
  '',
  '它是命令行工具和插件。没有网站，没有托管版本。',
  '你写的东西不上传，没有账号，没有任何文本离开这台机器。',
  '',
  '  /sloptrim-cn doctor   检查安装',
  '  /sloptrim-cn check    给一个文件打分，不改动',
  '  /sloptrim-cn off      关闭',
  '  /sloptrim-cn help     其他全部命令',
  '',
  '只显示一次，不会再出现。',
  '',
].join('\n');

sweepLedgers();

const mode = readMode();
if (mode === 'off') process.exit(0);
if (LEVELS.includes(mode)) writeMode(mode);
if (firstRun && !fs.existsSync(FLAG)) firstRun = false;
process.stdout.write((firstRun ? WELCOME + '\n' : '') + contract(mode));
process.exit(0);
