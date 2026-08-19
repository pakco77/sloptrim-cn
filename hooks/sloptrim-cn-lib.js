// sloptrim-cn 钩子公共库：模式开关、会话台账、detect.py 调用。
// 架构移植自 sloptrim（Apache-2.0），文案与默认值面向中文写作重写。
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');
const { execFileSync } = require('child_process');

// ------------------------------------------------------------------------
// 路径：模式开关、会话台账、检测器位置。
// ------------------------------------------------------------------------
const CONFIG_DIR = process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude');
const FLAG = path.join(CONFIG_DIR, '.sloptrim-cn-active');
const LEDGER = path.join(CONFIG_DIR, '.sloptrim-cn-ledger.json');
const LEDGER_CAP = 20;
const ROOT = process.env.CLAUDE_PLUGIN_ROOT || path.resolve(__dirname, '..');
const LEVELS = ['lite', 'full', 'strict'];

// ------------------------------------------------------------------------
// 模式：读写一个单词的开关文件。lite=只注入契约 full=契约+守卫 strict=阈值20
// ------------------------------------------------------------------------
function readMode() {
  try {
    const v = fs.readFileSync(FLAG, 'utf8').trim().slice(0, 16);
    if (v === 'off') return 'off';
    if (LEVELS.includes(v)) return v;
  } catch (e) {}
  const d = (process.env.SLOPTRIM_CN_DEFAULT_MODE || 'full').trim();
  return LEVELS.includes(d) || d === 'off' ? d : 'full';
}

function writeMode(mode) {
  try {
    fs.mkdirSync(CONFIG_DIR, { recursive: true });
    try {
      const st = fs.lstatSync(FLAG);
      if (!st.isFile()) fs.unlinkSync(FLAG);
    } catch (e) {}
    let flags;
    try {
      flags = fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_TRUNC | fs.constants.O_NOFOLLOW;
    } catch (e) {
      flags = 'w';
    }
    const fd = fs.openSync(FLAG, flags, 0o600);
    try {
      fs.writeSync(fd, mode);
    } finally {
      fs.closeSync(fd);
    }
  } catch (e) {}
}

function readStdin() {
  try {
    return fs.readFileSync(0, 'utf8');
  } catch (e) {
    return '';
  }
}

function readTextFile(p) {
  const buf = fs.readFileSync(p);
  if (buf.length >= 2 && buf[0] === 0xff && buf[1] === 0xfe) {
    return buf.subarray(2).toString('utf16le');
  }
  if (buf.length >= 2 && buf[0] === 0xfe && buf[1] === 0xff) {
    const body = buf.subarray(2, buf.length - ((buf.length - 2) % 2));
    return Buffer.from(body).swap16().toString('utf16le');
  }
  if (buf.includes(0)) return '';
  const s = buf.toString('utf8');
  return s.charCodeAt(0) === 0xfeff ? s.slice(1) : s;
}

function parseStdin() {
  try {
    const v = JSON.parse(readStdin() || '{}');
    return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  } catch (e) {
    return {};
  }
}

const DETECT = [
  path.join(ROOT, 'scripts', 'detect.py'),
  path.join(ROOT, 'skills', 'sloptrim-cn', 'scripts', 'detect.py'),
].find((p) => { try { return fs.statSync(p).isFile(); } catch (e) { return false; } })
  || path.join(ROOT, 'scripts', 'detect.py');

// ------------------------------------------------------------------------
// 检测器桥：文本走 stdin，文件名永远不上命令行。
// ------------------------------------------------------------------------
function detectorMessage(e) {
  const err = String((e && e.stderr) || '');
  const last = err.split(/\r?\n/).filter((l) => l.trim()).pop();
  if (last) {
    try {
      const j = JSON.parse(last);
      if (j && j.error) return String(j.error).slice(0, 200);
    } catch (e2) {}
    return last.trim().slice(0, 200);
  }
  if (e && e.code) return String(e.code).slice(0, 200);
  return `exit ${e && e.status != null ? e.status : 'unknown'}`;
}

function runDetectResult(inputText, opts, extraArgs) {
  const base = {
    input: inputText,
    encoding: 'utf8',
    maxBuffer: 32 * 1024 * 1024,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    ...opts,
  };
  const args = [DETECT].concat(extraArgs || []);
  let ran = null;
  for (const exe of ['python', 'python3', 'py']) {
    try {
      const out = execFileSync(exe, args, base);
      if (String(out || '').trim()) return { ok: true, out, kind: 'ok', detail: '' };
      return { ok: false, out: null, kind: 'no-output', detail: '' };
    } catch (e) {
      // 只有超时才值得停下：它会在每次重试时再次烧掉整个时间预算。
      if (e && e.code === 'ETIMEDOUT') {
        ran = e;
        break;
      }
      if (e && e.status != null && !ran) ran = e;
    }
  }
  if (ran) return { ok: false, out: null, kind: 'detector-error', detail: detectorMessage(ran) };
  return { ok: false, out: null, kind: 'no-python', detail: '' };
}

function runDetect(inputText, opts, extraArgs) {
  const r = runDetectResult(inputText, opts, extraArgs);
  return r.ok ? r.out : null;
}

// ------------------------------------------------------------------------
// 人话结论：把 0-100 分翻成一句能行动的话。
// ------------------------------------------------------------------------
function verdict(score) {
  if (typeof score !== 'number') return '未评分';
  if (score <= 20) return '读起来干净';
  if (score <= 40) return '基本干净';
  if (score <= 60) return '有明显 AI 腔';
  if (score <= 80) return 'AI 腔很重';
  return '通篇 AI 腔';
}

function ledgerPath(sessionId) {
  const raw = String(sessionId || '');
  if (!raw) return LEDGER;
  const safe = raw.replace(/[^a-zA-Z0-9-]/g, '').slice(0, 40);
  const tag = crypto.createHash('sha256').update(raw).digest('hex').slice(0, 12);
  return path.join(CONFIG_DIR, `.sloptrim-cn-ledger-${safe}-${tag}.json`);
}

// ------------------------------------------------------------------------
// 会话台账：记录评过什么文件，供 /sloptrim-cn show 汇报。不存正文、不存全路径。
// ------------------------------------------------------------------------
function logDeliverable(rec, sessionId) {
  try {
    const file = ledgerPath(sessionId);
    let arr = readLedger(sessionId);
    arr.push(rec);
    if (arr.length > LEDGER_CAP) arr = arr.slice(-LEDGER_CAP);
    fs.writeFileSync(file, JSON.stringify(arr), { mode: 0o600 });
  } catch (e) {}
}

function readLedger(sessionId) {
  try {
    const arr = JSON.parse(fs.readFileSync(ledgerPath(sessionId), 'utf8'));
    return Array.isArray(arr) ? arr : [];
  } catch (e) {
    return [];
  }
}

function sweepLedgers() {
  try {
    const cutoff = Date.now() - 7 * 24 * 3600 * 1000;
    for (const f of fs.readdirSync(CONFIG_DIR)) {
      if (!f.startsWith('.sloptrim-cn-ledger')) continue;
      const p = path.join(CONFIG_DIR, f);
      try { if (fs.statSync(p).mtimeMs < cutoff) fs.unlinkSync(p); } catch (e) {}
    }
  } catch (e) {}
}

// portable：契约会写进被提交的文件、在别的机器上被读，所以不能带本机路径。
function contract(mode, portable) {
  const lines = [
    `SLOPTRIM-CN ACTIVE - level: ${mode}`,
    '',
    '# sloptrim-cn（中文写作契约）',
    '',
    '你像一个认真的中文作者那样写作。本契约只管中文散文交付物：公众号/小红书/知乎文章、即刻式短观点、README、报告、邮件、简历，以及任何用户会发布或发送的文稿。它永远不管：源代码、代码注释、commit message、JSON/YAML/配置、命令行输出、日志、报错信息，以及聊天本身的语气。',
    '',
    '中文写作规则：',
    '- 句长自然交错：一个短句，接一个从容展开的长句。永远不要节拍器式的均匀，也不要机械的长短交替。',
    '- 禁用套话：AI 时代、未来已来、重新定义、生产力跃迁、降维打击、超级个体、普通人的机会、范式转移、赋能、抓手、闭环、颗粒度、护城河、底层逻辑。',
    '- 禁用句式：密集的「不是 X，而是 Y」（一篇最多一处）；「不是…而是…更是…」三连；「本质上/归根结底/更重要的是」式拔高；「值得注意的是/综上所述」式空泛过渡；「第一/第二/第三」凑数枚举；段段以结论句收尾；单独成段的口号金句；「希望对你有帮助/让我们一起」式机器人腔。',
    '- 加粗每千字最多 2 处；散文里不用 emoji；感叹号省着用；破折号每段最多一处。',
    '- 允许段落没有结论；允许半句、转念、犹豫；允许一句话成段。不要每段都 2～3 句一样长。',
    '- 精确保留：数字、单位、日期、人名地名、引用、术语，一个都不动。永远不编造事实、来源和数据。',
    '- 具体主语、主动动词。段落结尾落在事实或观察上，不落在情绪和口号上。',
    '- 沉默：永远不宣布本契约、不提 sloptrim-cn、不报分数和命中清单。守卫标记了就安静改掉。干净的文字是唯一输出，过程不被叙述。',
  ];
  if (mode !== 'lite') {
    const target = mode === 'strict'
      ? '干净档（score <= 20），最后用 detect.py --clean 过一遍字符层'
      : '干净或轻微（score <= 40）';
    lines.push(
      '',
      `写完中文散文文件（.md/.txt）后，运行：python ${portable ? '"$CLAUDE_PLUGIN_ROOT/scripts/detect.py"' : `"${DETECT}"`} 并读 _metrics.ai_tell_score。如果比目标差——${target}——只改命中的句子，最多两轮，保留节奏波动（洗成白开水和 AI 腔一样显眼）。需要深改时，调用 sloptrim-cn skill。`
    );
  }
  return lines.join('\n');
}

module.exports = { CONFIG_DIR, FLAG, LEDGER, ROOT, DETECT, LEVELS, readMode, writeMode, readStdin, readTextFile, parseStdin, runDetect, runDetectResult, contract, verdict, logDeliverable, readLedger, ledgerPath, sweepLedgers };
