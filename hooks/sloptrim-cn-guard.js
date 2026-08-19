#!/usr/bin/env node
// PostToolUse 钩子：给刚保存的中文散文打分，超阈值则提示只修命中段。
'use strict';
process.on('uncaughtException', () => process.exit(0));
process.on('unhandledRejection', () => process.exit(0));
const path = require('path');
const fs = require('fs');
const { readMode, parseStdin, readTextFile, runDetect, verdict, logDeliverable } = require('./sloptrim-cn-lib');

// ------------------------------------------------------------------------
// 范围：哪些文件算散文。MVP 只管纯文本，不碰任何二进制格式。
// ------------------------------------------------------------------------
const PROSE_EXT = new Set([
  '.md', '.mdx', '.markdown', '.txt', '.text', '.rst', '.org',
]);

if (require.main !== module) return;

const mode = readMode();
if (mode === 'off' || mode === 'lite') process.exit(0);

const input = parseStdin();
const sid = input.session_id;
const ti = input.tool_input || {};
const filePath = String(ti.file_path || '');
if (!filePath) process.exit(0);

const ext = path.extname(filePath).toLowerCase();
const base = path.basename(filePath);

if (/(^|[\\/])node_modules[\\/]|[\\/]\.git[\\/]|[\\/]memory[\\/]/i.test(filePath)) process.exit(0);

const selfRoot = process.env.CLAUDE_PLUGIN_ROOT || path.resolve(__dirname, '..');
try {
  const rel = path.relative(selfRoot, path.resolve(filePath));
  if (rel && !rel.startsWith('..') && !path.isAbsolute(rel)) process.exit(0);
} catch (e) { /* 路径无法解析：放行去打分 */ }

// 指令类文件是 Agent 自己的脚手架，不是交付物。文件名精确匹配，
// 因为 notes.txt、memory.txt 可能是用户真正写的散文。
const lowerBase = base.toLowerCase();
const SKIP_NAMES = new Set(['claude.md', 'claude.local.md', 'agents.md', 'agents.local.md',
  'skill.md', 'memory.md']);
const stem = lowerBase.slice(0, lowerBase.length - ext.length);
if (SKIP_NAMES.has(lowerBase)) process.exit(0);
if (!PROSE_EXT.has(ext) && ['claude', 'agents', 'skill', 'memory'].includes(stem)) process.exit(0);
if (!PROSE_EXT.has(ext)) process.exit(0);

// ------------------------------------------------------------------------
// 读取：纯文本在这里读，读完交给检测器。
// ------------------------------------------------------------------------
let text = '';
try {
  const stat = fs.statSync(filePath);
  if (!stat.isFile()) process.exit(0);
  if (stat.size > 512 * 1024) {
    logDeliverable({ t: Date.now(), file: base, kind: 'skipped',
      reason: 'size', size: stat.size, limit: 512 * 1024 }, sid);
    process.exit(0);
  }
  text = readTextFile(filePath);
} catch (e) {
  process.exit(0);
}

const out = runDetect(text, { timeout: 8000 });
if (out == null) process.exit(0);

let report;
try {
  report = JSON.parse(out);
} catch (e) {
  process.exit(0);
}
const m = report._metrics || {};
const score = m.ai_tell_score;
if (typeof score !== 'number') process.exit(0);

// ------------------------------------------------------------------------
// 汇报：要么一句人话提示，要么沉默。
// ------------------------------------------------------------------------
const labels = Object.entries(report)
  .filter(([k, v]) => !k.startsWith('_') && v && v.label)
  .map(([k, v]) => v.label)
  .slice(0, 5);

const threshold = mode === 'strict' ? 20 : 40;
const flagged = score > threshold && m.confidence !== 'none';

logDeliverable({ t: Date.now(), file: base, kind: 'scored', score,
  band: m.ai_tell_band, tells: labels, flagged,
  truncated: Boolean(m.truncated) }, sid);

if (!flagged) process.exit(0);

process.stdout.write(JSON.stringify({
  hookSpecificOutput: {
    hookEventName: 'PostToolUse',
    additionalContext:
      `sloptrim-cn: ${base} ${verdict(score)}（得分 ${score}，档位 ${m.band_label_zh || m.ai_tell_band}` +
      `${m.truncated ? '，仅扫描前 256 KB' : ''}）。命中：${labels.join('；')}。` +
      '完成前请只修改命中的句子（最多两轮，保留节奏波动，不要洗成白开水；数字、人名、引用、事实与立场一字不动）。',
  },
}));
process.exit(0);
