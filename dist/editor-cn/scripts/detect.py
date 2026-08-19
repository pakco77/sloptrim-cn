#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sloptrim-cn · 中文 AI 文风 Linter（检测器）

它回答的不是“这段文字是不是 AI 写的”，而是：
“这段文字是不是带着明显、重复、可识别的中文 AI 写作习惯。”

架构移植自 sloptrim（Apache-2.0, https://github.com/seyedehsanhadi/sloptrim），
模式库面向中文互联网写作（公众号 / 小红书 / 知乎 / 即刻 / AI 自媒体 / 汇报材料）重写。
只用 Python 标准库，无网络，无模型，纯本地。

用法：
  python detect.py article.md            # JSON：命中的 pattern + _metrics + 0-100 分
  python detect.py --pretty article.md   # 人类可读报告（中文）
  python detect.py --clean article.md    # 输出字符层清洗后的文本
  cat article.md | python detect.py      # 从标准输入读
"""

import argparse
import json
import math
import os
import re
import sys

VERSION = "0.1.0"

# 与原版一致的体量策略：纯文本最多读 512 KB，扫描前 256 KB。
FILE_LIMIT = 512 * 1024
SCAN_LIMIT = 256 * 1024

# ---------------------------------------------------------------------------
# 字符层（机器痕迹）：零宽 / 不可见字符、非标准空格。全角空格 U+3000 是中文
# 合法排版，不在此列。
# ---------------------------------------------------------------------------
INVISIBLE_RE = re.compile(
    "[​‌‍‎‏‪-‮⁠-⁤﻿"
    "\U000e0001-\U000e007f]"
)
NONSTD_SPACE_RE = re.compile("[   -   ]")
EMOJI_RE = re.compile(
    "[\U0001f000-\U0001faff☀-➿←-⇿⬀-⯿️]"
)

# ---------------------------------------------------------------------------
# 词表
# ---------------------------------------------------------------------------
RE_NOT_BUT = re.compile(r"不是[^。！？!?\n]{0,30}[，,]?而是|你以为[^。！？!?\n]{1,30}[，,]?其实|重要的不是|真正的问题不是|关键不在于[^。！？!?\n]{1,30}[，,]?而在于")
RE_NOT_BUT_MORE = re.compile(r"不是[^。！？!?\n]{0,30}而是[^。！？!?\n]{0,30}更是")
RE_FAKE_INSIGHT = re.compile(r"本质上|归根结底|说到底|这背后其实是|背后真正的|真正值得思考的是|这让我越来越确定|我越来越确信|最后你会发现|你会忽然发现|深层逻辑|底层逻辑|看穿本质")
RE_AI_ERA = re.compile(r"AI\s*时代|人工智能时代|未来已来|重新定义|生产力跃迁|降维打击|超级个体|普通人的机会|一场新的革命|范式转移|颠覆式创新|划时代|新纪元|风口之上|百年未有之大变局|拥抱变化")
RE_JARGON = re.compile(r"赋能|抓手|颗粒度|闭环|心智|组合拳|护城河|生态位|势能|打法|链路|复盘|沉淀|拉通|对齐|感知力|认知升级|思维模型")
RE_EMPTY_TRANSITION = re.compile(r"值得注意的是|需要明确的是|需要指出的是|需要强调的是|更值得关注的是|接下来我们|说到这里|看到这里|某种程度上|不得不说|综上所述|总而言之|总的来说|总体而言|换言之|换句话说|简单来说|坦白讲|实事求是地说")
RE_CHATBOT = re.compile(r"希望对你有帮助|希望这篇文章|如果你还有(任何)?问题|随时(告诉|联系)我|让我们一起|你学会了吗|学会了吗|赶紧去试试吧|快去试试吧|希望这篇内容能帮到你")
RE_VAGUE_QUANTITY = re.compile(r"越来越多的人|很多人|无数人|不少人|众所周知|大家都知道|有人说|网友纷纷|广大网友")
RE_AI_DISCLAIMER = re.compile(r"作为(一个|一名)?\s*(AI|人工智能|语言模型|AI助手|AI 助手)|我没有(个人)?(观点|情感|感受|经历)|我无法(亲自|真正)(体验|感受)")
RE_BOLD = re.compile(r"\*\*[^*\n]{2,40}\*\*")
RE_HEADER_SUMMARY = re.compile(r"本文|这篇(文章|推送|内容)?|我们将|将从|带你|聊聊|谈谈|聊一聊|盘点一下|深度解析")
RE_OPENER_3 = re.compile(r"^(第一|第二|第三|第四)[，,、：:]")
RE_OPENER_SEQ = re.compile(r"^(首先|其次|再次|然后|最后|一方面|另一方面)[，,、：:]")
RE_CLOSER = re.compile(r"(所以|因此|于是|总之|可见|这就是|这才是|正因如此)")
RE_EXHORT_CLOSE = re.compile(r"(加油|共勉|未来可期|一起成长|与你同行|一起进步|前程似锦)")

SEMANTIC_ONLY = [
    {"id": "over_complete", "label": "过度完整（每段都闭环、没有停顿和犹豫）",
     "suggestion": "允许段落没有结论；留一处转念、半句或未展开的想法。"},
    {"id": "prompt_echo", "label": "开头复述题目（第一句把选题又说了一遍）",
     "suggestion": "直接从事实、场景或判断进入，不要复述问题。"},
    {"id": "fake_anecdote", "label": "模板化个人经历（“我有个朋友”式万能故事）",
     "suggestion": "要么用真实细节，要么删掉故事，直接给判断。"},
    {"id": "flat_peace", "label": "和稀泥结尾（“没有绝对的对错，适合自己的才是最好的”）",
     "suggestion": "给出真实立场；没有立场就停在事实上。"},
]

# kind=density：按千字密度计分，norm=count*1000/chars，前 free 次不计，cap 封顶。
# kind=flag：触发即得 points 分。
PATTERNS = [
    {"id": "not_but", "label": "「不是 X，而是 Y」对立金句", "kind": "density",
     "weight": 6, "free": 1, "cap": 4,
     "suggestion": "一篇留一处即可；其余改成直接陈述 Y，或删掉对比框架。"},
    {"id": "not_but_more", "label": "「不是…而是…更是…」三连拔高", "kind": "density",
     "weight": 8, "free": 0, "cap": 3,
     "suggestion": "拆成两句人话，或只保留一层判断。"},
    {"id": "fake_insight", "label": "假洞察 / 强行拔高（本质上、归根结底…）", "kind": "density",
     "weight": 5, "free": 1, "cap": 4,
     "suggestion": "检查观点是否比事实更大；把拔高句换成具体事实或删掉。"},
    {"id": "ai_era", "label": "AI 时代套话（未来已来、降维打击…）", "kind": "density",
     "weight": 5, "free": 1, "cap": 4,
     "suggestion": "单独出现可留；密集出现时只保留有信息量的一两个。"},
    {"id": "jargon", "label": "互联网黑话（赋能、抓手、闭环、颗粒度…）", "kind": "density",
     "weight": 3, "free": 2, "cap": 4,
     "suggestion": "换成具体动作和具体对象：谁、做什么、做到什么程度。"},
    {"id": "empty_transition", "label": "空泛过渡（值得注意的是、综上所述…）", "kind": "density",
     "weight": 4, "free": 1, "cap": 4,
     "suggestion": "删掉过渡词，直接说事实或判断。"},
    {"id": "chatbot_tone", "label": "聊天机器人腔（希望对你有帮助、让我们一起…）", "kind": "density",
     "weight": 10, "free": 0, "cap": 3,
     "suggestion": "整句删除，不需要替代品。"},
    {"id": "bold_overuse", "label": "加粗总结句过密", "kind": "density",
     "weight": 3, "free": 2, "cap": 4,
     "suggestion": "一篇留 1～2 处加粗；其余还原为普通句子。"},
    {"id": "standalone_punch", "label": "金句强迫症（单独成段的口号句）", "kind": "density",
     "weight": 3, "free": 1, "cap": 4,
     "suggestion": "把金句并回它所属的段落，或改成有主语有事实的句子。"},
    {"id": "duizhang", "label": "对仗句连发（等长、同韵脚的句子对）", "kind": "density",
     "weight": 4, "free": 1, "cap": 3,
     "suggestion": "拆散对仗：让两句长度不同，其中一句补上具体信息。"},
    {"id": "short_runs", "label": "连续短句（≥4 句都不超过 12 字）", "kind": "density",
     "weight": 5, "free": 0, "cap": 3,
     "suggestion": "把其中两三句合并成有层次的长句，恢复节奏波动。"},
    {"id": "header_summary", "label": "标题后必跟总结句（“本文将从…”）", "kind": "density",
     "weight": 4, "free": 0, "cap": 3,
     "suggestion": "删掉预告句，标题下面直接进入内容。"},
    {"id": "vague_quantity", "label": "空泛数量（很多人、越来越多、众所周知…）", "kind": "density",
     "weight": 3, "free": 1, "cap": 3,
     "suggestion": "给数字、给来源，或者改成明确的限定（哪些人、哪个范围）。"},
    {"id": "ai_disclaimer", "label": "AI 自述泄漏（作为 AI、我没有观点…）", "kind": "density",
     "weight": 12, "free": 0, "cap": 2,
     "suggestion": "整句删除；这是模型痕迹，不属于文章。"},
    {"id": "emoji_overuse", "label": "表情符号过密（写作建议，不计分）", "kind": "density",
     "weight": 0, "free": 6, "cap": 1,
     "suggestion": "小红书除外；其他平台每千字超过 6 个就该收。"},
    {"id": "exclamation_overuse", "label": "感叹号过密（写作建议，不计分）", "kind": "density",
     "weight": 0, "free": 5, "cap": 1,
     "suggestion": "大部分感叹号改成句号，语气反而更强。"},
    {"id": "three_part", "label": "三段式强迫症（第一/第二/第三 或 首先/其次/最后 全链条）", "kind": "flag",
     "points": 12,
     "suggestion": "不一定凑三条：有几条说几条；或改成自然段落，去掉序号。"},
    {"id": "sentence_monotony", "label": "机械节奏：句长过于均匀", "kind": "flag",
     "points": 12,
     "suggestion": "加入一个两三字的短句，再放一个从容展开的长句；打破节拍器。"},
    {"id": "uniform_paragraphs", "label": "机械节奏：段落等长", "kind": "flag",
     "points": 10,
     "suggestion": "允许一句话成段，也允许一段话讲透；别让每段都 2～3 句。"},
    {"id": "over_closure", "label": "过度完整：每段都以结论句收尾", "kind": "flag",
     "points": 10,
     "suggestion": "删掉一半段尾结论，让段落停在事实上。"},
    {"id": "opener_repetition", "label": "段落开头复读（≥3 段以同一词开头）", "kind": "flag",
     "points": 8,
     "suggestion": "换主语、换切入角度；复读的开头只留一处。"},
    {"id": "invisible_chars", "label": "不可见 / 零宽字符（跨模型复制残留）", "kind": "flag",
     "points": 15,
     "suggestion": "用 detect.py --clean 清洗后再发布。"},
    {"id": "nonstandard_spaces", "label": "非标准空格（NBSP 等）", "kind": "flag",
     "points": 8,
     "suggestion": "用 detect.py --clean 归一化为普通空格。"},
    {"id": "exhort_close", "label": "口号式结尾（加油、共勉、未来可期…）", "kind": "flag",
     "points": 6,
     "suggestion": "结尾落在一个事实或一个具体判断上，不要喊口号。"},
]

BANDS = [
    (20, "clean", "干净"),
    (40, "light tells", "轻微腔调"),
    (60, "mixed", "混合"),
    (80, "heavy tells", "明显 AI 腔"),
    (10**9, "pervasive tells", "通篇 AI 腔"),
]


# ---------------------------------------------------------------------------
# 文本预处理
# ---------------------------------------------------------------------------
def load_allowlist(explicit):
    """用户自定义“我的常用表达”白名单。命中短语在扫描前移除。"""
    paths = []
    if explicit:
        paths.extend(explicit)
    env = os.environ.get("SLOPTRIM_CN_ALLOW", "").strip()
    if env:
        paths.extend(p for p in env.split(os.pathsep) if p)
    paths.append(os.path.join(os.getcwd(), ".sloptrim-cn-allow.txt"))
    paths.append(os.path.join(os.path.expanduser("~"), ".config", "sloptrim-cn", "allow.txt"))
    phrases, seen = [], set()
    for p in paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and line not in seen:
                        seen.add(line)
                        phrases.append(line)
        except OSError:
            continue
    return phrases


def preprocess(text, allow):
    """去掉代码块、行内代码、URL、图片，再应用白名单。返回 (分析文本, 白名单命中数)。"""
    text = re.sub(r"(?s)```.*?```", "\n", text)
    text = re.sub(r"(?s)~~~.*?~~~", "\n", text)
    text = re.sub(r"`[^`\n]*`", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    hits = 0
    for phrase in allow:
        n = text.count(phrase)
        if n:
            hits += n
            text = text.replace(phrase, "")
    return text, hits


def split_paragraphs(text):
    return [p.strip() for p in re.split(r"\n[ \t]*\n", text) if p.strip()]


def split_sentences(para):
    parts = re.split(r"(?<=[。！？!?…])|\n", para)
    return [p.strip() for p in parts if p.strip()]


def is_prose_para(p):
    if re.match(r"^\s{0,3}#{1,6}\s", p):
        return False
    if re.match(r"^\s*([-*+>]|\d+[.、)])\s", p):
        return False
    if p.startswith("|") or p.startswith("---"):
        return False
    return True


def slen(s):
    return len(re.sub(r"\s", "", s))


def cv(values):
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    if mean == 0:
        return 0.0
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(var) / mean


def clip(s, n=60):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------------------
# 主检测
# ---------------------------------------------------------------------------
def detect(text, allow=None):
    allow = allow or []
    truncated = len(text.encode("utf-8", "ignore")) > SCAN_LIMIT
    if truncated:
        raw = text.encode("utf-8", "ignore")[:SCAN_LIMIT]
        text = raw.decode("utf-8", "ignore")

    invisible_chars = len(INVISIBLE_RE.findall(text))
    nonstandard_spaces = len(NONSTD_SPACE_RE.findall(text))
    emoji_count = len(EMOJI_RE.findall(text))
    exclamation_count = text.count("！") + text.count("!")

    analysis, allowlist_hits = preprocess(text, allow)
    chars = max(slen(analysis), 1)
    paragraphs = split_paragraphs(analysis)
    prose_paras = [(i + 1, p) for i, p in enumerate(paragraphs) if is_prose_para(p)]

    sentences = []  # (para_idx, sentence)
    for idx, p in prose_paras:
        for s in split_sentences(p):
            if slen(s):
                sentences.append((idx, s))

    sent_lens = [slen(s) for _, s in sentences]
    para_lens = [slen(p) for _, p in prose_paras]
    length_cv = round(cv(sent_lens), 3) if len(sent_lens) >= 6 else None
    paragraph_cv = round(cv(para_lens), 3) if len(para_lens) >= 4 else None

    def regex_count(rx, scope=None, unit="sentence"):
        """在句级（或段级）范围内统计命中，返回 (count, samples)。"""
        items = scope if scope is not None else sentences
        count, samples = 0, []
        for idx, s in items:
            ms = rx.findall(s if unit == "sentence" else s)
            if ms:
                count += len(ms)
                if len(samples) < 3:
                    samples.append({"paragraph": idx, "text": clip(s)})
        return count, samples

    hits = {}   # id -> {label, count, samples, suggestion}
    score = 0.0

    def record(pid, count, samples):
        cfg = next(c for c in PATTERNS if c["id"] == pid)
        if count <= 0:
            return
        hits[pid] = {"label": cfg["label"], "count": count,
                     "samples": samples, "suggestion": cfg["suggestion"]}

    def add_density(pid, count, samples):
        cfg = next(c for c in PATTERNS if c["id"] == pid)
        if count <= 0:
            return
        # 免费额度是全文绝对次数：一篇出现一次「不是…而是…」不算病。
        billable = count - cfg["free"]
        # 建议类（weight=0）：仍按千字密度阈值报告，不参与计分
        if cfg["weight"] == 0:
            if count * 1000.0 / chars > cfg["free"]:
                record(pid, count, samples)
            return
        if billable <= 0:
            return
        over = billable * 1000.0 / chars
        nonlocal_score[0] += cfg["weight"] * min(over, cfg["cap"])
        record(pid, count, samples)

    def add_flag(pid, triggered, count, samples):
        if not triggered:
            return
        cfg = next(c for c in PATTERNS if c["id"] == pid)
        nonlocal_score[0] += cfg["points"]
        record(pid, count, samples)

    nonlocal_score = [0.0]

    # --- 密度类 ---
    for pid, rx in [
        ("not_but", RE_NOT_BUT),
        ("not_but_more", RE_NOT_BUT_MORE),
        ("fake_insight", RE_FAKE_INSIGHT),
        ("ai_era", RE_AI_ERA),
        ("jargon", RE_JARGON),
        ("empty_transition", RE_EMPTY_TRANSITION),
        ("chatbot_tone", RE_CHATBOT),
        ("vague_quantity", RE_VAGUE_QUANTITY),
        ("ai_disclaimer", RE_AI_DISCLAIMER),
    ]:
        c, s = regex_count(rx)
        add_density(pid, c, s)

    c, s = regex_count(RE_BOLD, scope=[(i, p) for i, p in prose_paras], unit="para")
    add_density("bold_overuse", c, s)

    # 单独成段的口号句：无内部逗号、≤20 字、非标题列表；先剥掉 ** 等强调符号再判定
    punch, punch_samples = 0, []
    for idx, p in prose_paras:
        p2 = p.replace("**", "").replace("__", "").replace("*", "")
        if "，" not in p2 and "," not in p2 and "、" not in p2 and slen(p2) <= 20 \
                and not re.search(r"[，,；;：:]", p2) and len(split_sentences(p2)) == 1:
            punch += 1
            if len(punch_samples) < 3:
                punch_samples.append({"paragraph": idx, "text": clip(p)})
    add_density("standalone_punch", punch, punch_samples)

    # 对仗句对：相邻两句均 ≤18 字、内容不同，同尾字（±1 长）或同首字（严格等长）
    dui, dui_samples = 0, []
    for a, b in zip(sentences, sentences[1:]):
        sa, sb = a[1].rstrip("。！？!？"), b[1].rstrip("。！？!?")
        la, lb = slen(sa), slen(sb)
        if sa == sb or not (5 <= la <= 18 and 5 <= lb <= 18):
            continue  # 完全相同的相邻句是复读，不是对仗
        if (abs(la - lb) <= 1 and sa[-1:] == sb[-1:]) or (la == lb and sa[:1] == sb[:1]):
            dui += 1
            if len(dui_samples) < 3:
                dui_samples.append({"paragraph": b[0], "text": clip(sa + " / " + sb)})
    add_density("duizhang", dui, dui_samples)

    # 连续短句：≥4 句连发、每句 ≤12 字（按 run 计数）
    runs, run_samples, cur = 0, [], []
    for idx, s in sentences + [(None, "")]:
        if idx is not None and slen(s) <= 12:
            cur.append((idx, s))
        else:
            if len(cur) >= 4:
                runs += 1
                if len(run_samples) < 3:
                    run_samples.append({"paragraph": cur[0][0],
                                        "text": clip("".join(x[1] for x in cur))})
            cur = []
    add_density("short_runs", runs, run_samples)

    # 标题后必跟总结句
    hs, hs_samples = 0, []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^\s{0,3}#{1,6}\s", line):
            for j in range(i + 1, min(i + 4, len(lines))):
                nxt = lines[j].strip()
                if nxt:
                    if RE_HEADER_SUMMARY.search(nxt) and is_prose_para(nxt):
                        hs += 1
                        if len(hs_samples) < 3:
                            hs_samples.append({"paragraph": None, "text": clip(nxt)})
                    break
    add_density("header_summary", hs, hs_samples)

    # 表情 / 感叹号（建议类，不计分）
    add_density("emoji_overuse", emoji_count,
                [{"paragraph": None, "text": "全文共 %d 个表情符号" % emoji_count}])
    add_density("exclamation_overuse", exclamation_count,
                [{"paragraph": None, "text": "全文共 %d 个感叹号" % exclamation_count}])

    # --- 触发类 ---
    # 三段式：枚举标记常出现在句首而非段首，所以在句级扫描
    openers3, openers_seq = set(), set()
    opener_where = {}
    for idx, s in sentences:
        m = RE_OPENER_3.match(s)
        if m:
            openers3.add(m.group(1))
            opener_where.setdefault(m.group(1), idx)
        m = RE_OPENER_SEQ.match(s)
        if m:
            openers_seq.add(m.group(1))
            opener_where.setdefault(m.group(1), idx)
    chain3 = len(openers3) >= 3
    chain_seq = len(openers_seq & {"首先", "其次", "再次"}) >= 2 and "最后" in openers_seq \
        or len(openers_seq) >= 3
    trig = chain3 or chain_seq
    add_flag("three_part", trig, len(openers3) + len(openers_seq),
             [{"paragraph": None, "text": "段落开头枚举：" + "、".join(sorted(openers3 | openers_seq))}] if trig else [])

    add_flag("sentence_monotony",
             length_cv is not None and length_cv < 0.35 and len(sent_lens) >= 8,
             1 if (length_cv is not None and length_cv < 0.35 and len(sent_lens) >= 8) else 0,
             [{"paragraph": None, "text": "句长变异系数 %.2f（人类写作通常 > 0.35）" % (length_cv or 0)}])

    add_flag("uniform_paragraphs",
             paragraph_cv is not None and paragraph_cv < 0.25 and len(para_lens) >= 5,
             1 if (paragraph_cv is not None and paragraph_cv < 0.25 and len(para_lens) >= 5) else 0,
             [{"paragraph": None, "text": "段长变异系数 %.2f（每段几乎一样长）" % (paragraph_cv or 0)}])

    # 段段有结论：≥4 段中超过一半以结论词收尾
    closers = [idx for idx, p in prose_paras
               if split_sentences(p) and RE_CLOSER.match(split_sentences(p)[-1])]
    over_close = len(prose_paras) >= 4 and len(closers) > len(prose_paras) / 2
    add_flag("over_closure", over_close, len(closers),
             [{"paragraph": closers[0], "text": "超过一半的段落以「所以/因此/这就是…」收尾"}] if over_close else [])

    # 段首复读
    from collections import Counter
    heads = Counter(re.sub(r"\s", "", p)[:2] for _, p in prose_paras if slen(p) >= 2)
    common = [(h, n) for h, n in heads.most_common(1) if n >= 3]
    add_flag("opener_repetition", bool(common), common[0][1] if common else 0,
             [{"paragraph": None, "text": "「%s」开了 %d 个段落" % (common[0][0], common[0][1])}] if common else [])

    add_flag("invisible_chars", invisible_chars > 0, invisible_chars,
             [{"paragraph": None, "text": "发现 %d 个不可见/零宽字符" % invisible_chars}] if invisible_chars else [])
    add_flag("nonstandard_spaces", nonstandard_spaces > 0, nonstandard_spaces,
             [{"paragraph": None, "text": "发现 %d 个非标准空格" % nonstandard_spaces}] if nonstandard_spaces else [])

    last_para = prose_paras[-1][1] if prose_paras else ""
    exhort = bool(RE_EXHORT_CLOSE.search(last_para)) and slen(last_para) <= 40
    add_flag("exhort_close", exhort, 1 if exhort else 0,
             [{"paragraph": prose_paras[-1][0] if prose_paras else None, "text": clip(last_para)}] if exhort else [])

    # --- 汇总 ---
    final = min(100, int(round(nonlocal_score[0])))
    for hi, (en, zh) in [(b[0], (b[1], b[2])) for b in BANDS]:
        if final <= hi:
            band, band_zh = en, zh
            break

    if chars < 150:
        confidence = "none"
    elif chars < 400:
        confidence = "low"
    else:
        confidence = "normal"

    out = dict(hits)
    out["_metrics"] = {
        "version": VERSION,
        "chars": chars,
        "sentences": len(sentences),
        "paragraphs": len(prose_paras),
        "length_cv": length_cv,
        "paragraph_cv": paragraph_cv,
        "invisible_chars": invisible_chars,
        "nonstandard_spaces": nonstandard_spaces,
        "emoji_count": emoji_count,
        "exclamation_count": exclamation_count,
        "allowlist_hits": allowlist_hits,
        "ai_tell_score": final,
        "ai_tell_band": band,
        "band_label_zh": band_zh,
        "confidence": confidence,
        "truncated": truncated,
        "semantic_only": [p["id"] for p in SEMANTIC_ONLY],
    }
    return out


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------
def verdict_zh(score):
    if score <= 20:
        return "读起来干净"
    if score <= 40:
        return "基本干净"
    if score <= 60:
        return "有明显 AI 腔"
    if score <= 80:
        return "AI 腔很重"
    return "通篇 AI 腔"


def pretty(report):
    m = report["_metrics"]
    lines = ["Score: %d / 100（%s · %s）" % (m["ai_tell_score"], m["ai_tell_band"], m["band_label_zh"])]
    if m["confidence"] == "none":
        lines.append("（文本太短，分数仅供参考）")
    lines.append("")
    entries = [(pid, v) for pid, v in report.items() if not pid.startswith("_")]
    if not entries:
        lines.append("未命中任何已知中文 AI 腔模式。")
    else:
        lines.append("命中：")
        hit_paras = {}
        for pid, v in entries:
            paras = sorted({s["paragraph"] for s in v["samples"] if s.get("paragraph")})
            for p in paras:
                hit_paras[p] = hit_paras.get(p, 0) + 1
            where = (" —— 第 %s 段" % "、".join(map(str, paras))) if paras else ""
            lines.append("- %s × %d%s" % (v["label"], v["count"], where))
        lines.append("")
        lines.append("建议：")
        for pid, v in entries[:3]:
            lines.append("- %s：%s" % (v["label"], v["suggestion"]))
        if hit_paras:
            top = sorted(hit_paras, key=lambda p: -hit_paras[p])[:3]
            lines.append("- 优先修改第 %s 段；只改命中句，保留数字、事实与立场。"
                         % "、".join(map(str, sorted(top))))
    sem = m.get("semantic_only") or []
    if sem:
        lines.append("")
        lines.append("需要通读判断（检测器不覆盖）：")
        for p in SEMANTIC_ONLY:
            if p["id"] in sem:
                lines.append("- %s" % p["label"])
    return "\n".join(lines)


def clean_text(text):
    text = INVISIBLE_RE.sub("", text)
    text = NONSTD_SPACE_RE.sub(" ", text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)
    return text


def read_input(path):
    if path:
        with open(path, "rb") as f:
            raw = f.read(FILE_LIMIT + 1)
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "ignore")
    return sys.stdin.read()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sloptrim-cn detect",
                                 description="中文 AI 文风 Linter（本地、纯标准库）")
    ap.add_argument("file", nargs="?", help=".md / .txt 文件；缺省读标准输入")
    ap.add_argument("--pretty", action="store_true", help="输出人类可读中文报告")
    ap.add_argument("--clean", action="store_true", help="输出字符层清洗后的文本")
    ap.add_argument("--allow", action="append", help="额外的白名单文件（可多次）")
    ap.add_argument("--version", action="store_true", help="打印版本号")
    args = ap.parse_args(argv)

    if args.version:
        print(VERSION)
        return 0

    text = read_input(args.file)
    if args.clean:
        sys.stdout.write(clean_text(text))
        return 0

    report = detect(text, load_allowlist(args.allow))
    if args.pretty:
        print(pretty(report))
    else:
        json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
